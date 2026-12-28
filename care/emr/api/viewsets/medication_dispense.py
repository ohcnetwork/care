from decimal import Decimal

from django.db.models import Count, Q
from django_filters import rest_framework as filters
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response

from care.emr.api.viewsets.base import (
    EMRBaseViewSet,
    EMRCreateMixin,
    EMRListMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRUpsertMixin,
)
from care.emr.locks.billing import DispenseOrderLock, InventoryItemLock
from care.emr.models.encounter import Encounter
from care.emr.models.location import FacilityLocation
from care.emr.models.medication_dispense import MedicationDispense
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.emr.resources.charge_item.handle_charge_item_cancel import (
    handle_charge_item_cancel,
)
from care.emr.resources.charge_item.spec import (
    ChargeItemResourceOptions,
    ChargeItemStatusOptions,
)
from care.emr.resources.encounter.spec import EncounterListSpec
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.emr.resources.medication.dispense.dispense_order import (
    MedicationDispenseOrderStatusOptions,
)
from care.emr.resources.medication.dispense.spec import (
    MEDICATION_DISPENSE_CANCELLED_STATUSES,
    MedicationDispenseReadSpec,
    MedicationDispenseRetrieveSpec,
    MedicationDispenseUpdateSpec,
    MedicationDispenseWriteSpec,
)
from care.emr.resources.medication.request.spec import MedicationRequestDispenseStatus
from care.security.authorization.base import AuthorizationController
from care.utils.filters.dummy_filter import DummyBooleanFilter, DummyUUIDFilter
from care.utils.filters.multiselect import MultiSelectFilter
from care.utils.lock import ObjectLocked
from care.utils.shortcuts import get_object_or_404


class MedicationDispenseFilters(filters.FilterSet):
    status = MultiSelectFilter(field_name="status")
    category = filters.CharFilter(lookup_expr="iexact")
    encounter = filters.UUIDFilter(field_name="encounter__external_id")
    patient = filters.UUIDFilter(field_name="patient__external_id")
    item = filters.UUIDFilter(field_name="item__external_id")
    authorizing_prescription = filters.UUIDFilter(
        field_name="authorizing_request__prescription__external_id"
    )
    authorizing_request = filters.UUIDFilter(
        field_name="authorizing_request__external_id"
    )

    exclude_status = MultiSelectFilter(field_name="status", exclude=True)
    location = DummyUUIDFilter(field_name="location__external_id")
    include_children = DummyBooleanFilter()
    order = filters.UUIDFilter(field_name="order__external_id")


class MedicationDispenseViewSet(
    EMRCreateMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRListMixin,
    EMRUpsertMixin,
    EMRBaseViewSet,
):
    database_model = MedicationDispense
    pydantic_model = MedicationDispenseWriteSpec
    pydantic_update_model = MedicationDispenseUpdateSpec
    pydantic_read_model = MedicationDispenseReadSpec
    pydantic_retrieve_model = MedicationDispenseRetrieveSpec
    filterset_class = MedicationDispenseFilters
    filter_backends = [filters.DjangoFilterBackend, OrderingFilter]
    ordering_fields = ["created_date", "modified_date"]

    def get_serializer_create_context(self):
        return {"user": self.request.user}

    def validate_order(self, order):
        if order and order.status in [
            MedicationDispenseOrderStatusOptions.abandoned.value,
            MedicationDispenseOrderStatusOptions.entered_in_error.value,
        ]:
            raise ValidationError("Dispense order is abandoned or entered in error")

    def perform_create(self, instance):
        with DispenseOrderLock([instance.order_id]) as lock:
            order = lock.orders.get(instance.order_id)
            self.validate_order(order)
            instance.order = order
            self.create_with_inventory_lock(instance)

    def create_with_inventory_lock(self, instance):
        with InventoryItemLock(instance.item):
            net_content = instance.item.net_content
            if Decimal(net_content) < Decimal(instance.quantity):
                raise ValidationError("Inventory item does not have enough stock")
            super().perform_create(instance)
            if instance.item.product.charge_item_definition:
                charge_item = apply_charge_item_definition(
                    instance.item.product.charge_item_definition,
                    instance.patient,
                    instance.encounter.facility,
                    encounter=instance.encounter,
                    quantity=instance.quantity,
                )
                charge_item.service_resource = (
                    ChargeItemResourceOptions.medication_dispense.value
                )
                charge_item.service_resource_id = str(instance.external_id)
                charge_item.created_by = self.request.user
                charge_item.updated_by = self.request.user
                if (
                    instance.authorizing_request
                    and instance.authorizing_request.requester
                ):
                    charge_item.performer_actor = instance.authorizing_request.requester
                charge_item.save()
                instance.charge_item = charge_item
                instance.save(update_fields=["charge_item", "modified_date"])
            sync_inventory_item(inventory_item=instance.item)
            if instance._fully_dispensed is not None and instance.authorizing_request:  # noqa
                if instance._fully_dispensed:  # noqa
                    instance.authorizing_request.dispense_status = (
                        MedicationRequestDispenseStatus.complete.value
                    )
                else:
                    instance.authorizing_request.dispense_status = (
                        MedicationRequestDispenseStatus.partial.value
                    )
                instance.authorizing_request.save()

    def authorize_location_write(self, location):
        if not AuthorizationController.call(
            "can_write_location_medication_dispense", self.request.user, location
        ):
            raise PermissionDenied(
                "You do not have permission to write medication dispenses"
            )

    def authorize_create(self, instance):
        """
        Creates only require permission to the location as the pharmacist will likely
        not have access to the encounter
        """
        location = instance.location
        location_obj = get_object_or_404(FacilityLocation, external_id=location)
        self.authorize_location_write(location_obj)

    def authorize_update(self, request_obj, model_instance):
        self.authorize_location_write(model_instance.location)

    def authorize_retrieve(self, model_instance):
        if not AuthorizationController.call(
            "can_list_location_medication_dispense",
            self.request.user,
            model_instance.location,
        ) and not AuthorizationController.call(
            "can_view_medication_dispense_for_encounter",
            self.request.user,
            model_instance.encounter,
        ):
            raise PermissionDenied(
                "You do not have permission to read medication dispense"
            )

    def validate_data(self, instance, model_obj=None):
        if model_obj and model_obj.status in MEDICATION_DISPENSE_CANCELLED_STATUSES:
            raise ValidationError("No updates allowed on cancelled medication dispense")
        return super().validate_data(instance, model_obj)

    def perform_update(self, instance):
        if hasattr(instance, "_original_order_id"):
            original_order_id = instance._original_order_id  # noqa: SLF001
        else:
            original_order_id = MedicationDispense.objects.values_list(
                "order_id", flat=True
            ).get(pk=instance.pk)
        with DispenseOrderLock([original_order_id, instance.order_id]) as lock:
            self.validate_order(lock.orders.get(original_order_id))
            order = lock.orders.get(instance.order_id)
            self.validate_order(order)
            instance.order = order
            return self.update_with_inventory_lock(instance, original_order_id)

    def update_with_inventory_lock(self, instance, original_order_id):
        with InventoryItemLock(instance.item):
            current_obj = MedicationDispense.objects.get(id=instance.id)
            # Reject a stale membership snapshot rather than moving it back.
            if current_obj.order_id != original_order_id:
                raise ObjectLocked
            self.validate_data(None, current_obj)
            if (
                current_obj.status != instance.status
                and instance.status in MEDICATION_DISPENSE_CANCELLED_STATUSES
            ):
                if instance.charge_item:
                    # Perform Cancellation of charge items as well
                    handle_charge_item_cancel(instance.charge_item)
                    instance.charge_item.status = ChargeItemStatusOptions.aborted.value
                    instance.charge_item.save()
                if instance.authorizing_request:
                    instance.authorizing_request.dispense_status = (
                        MedicationRequestDispenseStatus.incomplete.value
                    )
                    instance.authorizing_request.updated_by = self.request.user
                    instance.authorizing_request.save(
                        update_fields=["dispense_status", "updated_by", "modified_date"]
                    )
                instance.authorizing_request = None
            super().perform_update(instance)
            sync_inventory_item(inventory_item=instance.item)
            if instance.authorizing_request and instance._fully_dispensed is not None:  # noqa
                if instance._fully_dispensed:  # noqa
                    instance.authorizing_request.dispense_status = (
                        MedicationRequestDispenseStatus.complete.value
                    )
                else:
                    instance.authorizing_request.dispense_status = (
                        MedicationRequestDispenseStatus.partial.value
                    )
                instance.authorizing_request.updated_by = self.request.user
                instance.authorizing_request.save(
                    update_fields=["dispense_status", "updated_by", "modified_date"]
                )
            return instance

    def authorize_location_read(self, location):
        if not AuthorizationController.call(
            "can_list_location_medication_dispense", self.request.user, location
        ):
            raise PermissionDenied(
                "You do not have permission to read medication dispenses"
            )

    def authorize_encounter_read(self, encounter):
        if not AuthorizationController.call(
            "can_view_medication_dispense_for_encounter",
            self.request.user,
            encounter,
        ):
            raise PermissionDenied(
                "You do not have permission to read medication dispenses"
            )

    def get_queryset(self):
        queryset = super().get_queryset()

        if self.action in ["list", "summary"]:
            if "location" in self.request.GET:
                include_children = (
                    self.request.GET.get("include_children", "false").lower() == "true"
                )
                location = get_object_or_404(
                    FacilityLocation, external_id=self.request.GET.get("location")
                )
                self.authorize_location_read(location)
                if include_children:
                    queryset = queryset.filter(
                        Q(location=location)
                        | Q(location__parent_cache__overlap=[location.id])
                    )
                else:
                    queryset = queryset.filter(location=location)
            elif "encounter" in self.request.GET:
                encounter = get_object_or_404(
                    Encounter, external_id=self.request.GET.get("encounter")
                )
                self.authorize_encounter_read(encounter)
                queryset = queryset.filter(encounter=encounter)
            else:
                raise ValidationError("Location or encounter is required")
        return queryset

    @action(methods=["GET"], detail=False)
    def summary(self, request, *args, **kwargs):
        queryset = (
            self.filter_queryset(self.get_queryset())
            .values("encounter_id")
            .order_by("encounter_id")
            .annotate(dcount=Count("encounter_id"))
        )
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        if page is not None:
            encounters = Encounter.objects.filter(
                id__in=[x["encounter_id"] for x in page]
            )
            encounters = {
                x.id: EncounterListSpec.serialize(x).to_json() for x in encounters
            }
            data = [
                {
                    "encounter": encounters.get(x["encounter_id"], None),
                    "count": x["dcount"],
                }
                for x in page
            ]
            return paginator.get_paginated_response(data)
        return Response({})

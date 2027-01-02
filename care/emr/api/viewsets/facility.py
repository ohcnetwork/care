from django.db.models import Exists, OuterRef, Q
from django.utils.decorators import method_decorator
from django_filters import BooleanFilter, CharFilter, FilterSet, NumberFilter
from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters as drf_filters
from rest_framework import serializers
from rest_framework.decorators import action, parser_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from care.emr.api.viewsets.base import EMRModelReadOnlyViewSet, EMRModelViewSet
from care.emr.models import Availability, Organization, SchedulableResource
from care.emr.models.facility_config import FacilityMonetoryConfig
from care.emr.models.organization import FacilityOrganizationUser, OrganizationUser
from care.emr.resources.facility.spec import (
    FacilityCreateSpec,
    FacilityInvoiceExpressionSpec,
    FacilityMinimalReadSpec,
    FacilityMonetaryCodeSpec,
    FacilityReadSpec,
    FacilityRetrieveSpec,
)
from care.emr.resources.scheduling.schedule.spec import (
    SchedulableResourceTypeOptions,
    SlotTypeOptions,
)
from care.emr.resources.user.spec import PublicUserReadSpec, UserRetrieveSpec, UserSpec
from care.facility.models import Facility
from care.security.authorization import AuthorizationController
from care.users.models import User
from care.utils.file_uploads.cover_image import delete_cover_image, upload_cover_image
from care.utils.models.validators import (
    cover_image_validator,
    custom_image_extension_validator,
)
from care.utils.shortcuts import get_object_or_404
from care.utils.time_util import care_now


class FacilityImageUploadSerializer(serializers.ModelSerializer):
    cover_image = serializers.ImageField(
        required=True,
        write_only=True,
        validators=[custom_image_extension_validator, cover_image_validator],
    )
    read_cover_image_url = serializers.URLField(read_only=True)

    class Meta:
        model = Facility
        # Check DRYpermissions before updating
        fields = ("cover_image", "read_cover_image_url")

    def save(self, **kwargs):
        facility: Facility = self.instance
        image = self.validated_data["cover_image"]
        facility.cover_image_url = upload_cover_image(
            image,
            str(facility.external_id),
            "cover_images",
            facility.cover_image_url,
        )
        facility.save(update_fields=["cover_image_url"])
        return facility


class GeoOrganizationFilter(filters.UUIDFilter):
    def filter(self, qs, value):
        if value:
            organization = get_object_or_404(Organization, external_id=value)
            return qs.filter(geo_organization_cache__overlap=[organization.id])
        return qs


class FacilityFilters(filters.FilterSet):
    name = CharFilter(field_name="name", lookup_expr="icontains")
    facility_type = NumberFilter(field_name="facility_type")
    organization = GeoOrganizationFilter()
    phone_number = CharFilter(field_name="phone_number", lookup_expr="iexact")
    has_doctor_availability = BooleanFilter(method="filter_doctor_availability")

    def filter_doctor_availability(self, queryset, name, value):
        available_appointments = Availability.objects.filter(
            schedule__resource__facility_id=OuterRef("pk"),
            schedule__resource__resource_type=(
                SchedulableResourceTypeOptions.practitioner.value
            ),
            schedule__resource__user__is_active=True,
            schedule__resource__user__is_service_account=False,
            schedule__resource__user__deleted=False,
            schedule__resource__deleted=False,
            schedule__deleted=False,
            schedule__is_public=True,
            schedule__valid_to__gte=care_now(),
            deleted=False,
            slot_type=SlotTypeOptions.appointment.value,
            tokens_per_slot__gt=0,
        ).exclude(availability=[])
        return queryset.filter(
            Exists(available_appointments)
            if value
            else ~Exists(available_appointments)
        )


class FacilityViewSet(EMRModelViewSet):
    database_model = Facility
    pydantic_model = FacilityCreateSpec
    pydantic_read_model = FacilityReadSpec
    pydantic_retrieve_model = FacilityRetrieveSpec
    filterset_class = FacilityFilters
    filter_backends = [DjangoFilterBackend]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.is_superuser:
            return qs
        organization_ids = list(
            OrganizationUser.objects.filter(user=self.request.user).values_list(
                "organization_id", flat=True
            )
        )
        return qs.filter(
            Q(
                id__in=FacilityOrganizationUser.objects.filter(
                    user=self.request.user
                ).values_list("organization__facility_id")
            )
            | Q(geo_organization_cache__overlap=organization_ids)
        )

    def authorize_create(self, instance):
        if not AuthorizationController.call("can_create_facility", self.request.user):
            raise PermissionDenied("You do not have permission to create Facilities")

    def authorize_update(self, request_obj, model_instance):
        if not AuthorizationController.call(
            "can_update_facility_obj", self.request.user, model_instance
        ):
            raise PermissionDenied("You do not have permission to create Facilities")

    def authorize_destroy(self, instance):
        if not self.request.user.is_superuser:
            raise PermissionDenied("Only Super Admins can delete Facilities")

    @method_decorator(parser_classes([MultiPartParser]))
    @action(methods=["POST", "DELETE"], detail=True)
    def cover_image(self, request, external_id):
        facility = self.get_object()
        self.authorize_update({}, facility)

        if request.method == "POST":
            serializer = FacilityImageUploadSerializer(facility, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        if request.method == "DELETE":
            if not facility.cover_image_url:
                return Response({"detail": "No cover image to delete"}, status=404)
            delete_cover_image(facility.cover_image_url, "cover_images")
            facility.cover_image_url = None
            facility.save()
            return Response(status=204)
        return Response({"detail": "Method not allowed"}, status=405)

    @extend_schema(
        request=FacilityMonetaryCodeSpec,
    )
    @action(methods=["POST"], detail=True)
    def set_monetary_config(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        facility_monetory_config = FacilityMonetoryConfig.get_monetory_config(
            instance.id
        )
        serializer_obj = FacilityMonetaryCodeSpec.model_validate(
            request.data,
            context={
                "is_update": True,
                "object": facility_monetory_config,
                **self.get_serializer_update_context(),
            },
        )
        model_instance = serializer_obj.de_serialize(obj=facility_monetory_config)
        model_instance.updated_by = request.user
        model_instance.save()
        instance = self.get_object()
        return Response(
            self.get_retrieve_pydantic_model().serialize(instance).to_json()
        )

    @extend_schema(
        request=FacilityInvoiceExpressionSpec,
    )
    @action(methods=["POST"], detail=True)
    def set_invoice_expression(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        facility_monetory_config = FacilityMonetoryConfig.get_monetory_config(
            instance.id
        )
        request_params = FacilityInvoiceExpressionSpec(**request.data)
        facility_monetory_config.invoice_number_expression = (
            request_params.invoice_number_expression
        )
        facility_monetory_config.updated_by = request.user
        facility_monetory_config.save()
        instance = self.get_object()
        return Response(
            self.get_retrieve_pydantic_model().serialize(instance).to_json()
        )


class FacilitySchedulableUsersViewSet(EMRModelReadOnlyViewSet):
    database_model = User
    pydantic_read_model = PublicUserReadSpec
    authentication_classes = []
    permission_classes = []

    def get_queryset(self):
        return User.objects.filter(
            id__in=SchedulableResource.objects.filter(
                facility__external_id=self.kwargs["facility_external_id"]
            ).values("user_id")
        )


class FacilityUserFilter(FilterSet):
    username = CharFilter(field_name="username", lookup_expr="icontains")
    is_service_account = BooleanFilter(field_name="is_service_account")


class FacilityUsersViewSet(EMRModelReadOnlyViewSet):
    database_model = User
    pydantic_read_model = UserSpec
    pydantic_retrieve_model = UserRetrieveSpec
    filterset_class = FacilityUserFilter
    filter_backends = [DjangoFilterBackend, drf_filters.SearchFilter]
    search_fields = ["first_name", "last_name", "username"]

    def get_queryset(self):
        return User.objects.filter(
            id__in=FacilityOrganizationUser.objects.filter(
                organization__facility__external_id=self.kwargs["facility_external_id"]
            ).values("user_id")
        )


class AllFacilityViewSet(EMRModelReadOnlyViewSet):
    permission_classes = ()
    authentication_classes = ()

    database_model = Facility
    pydantic_read_model = FacilityMinimalReadSpec
    filterset_class = FacilityFilters
    filter_backends = (filters.DjangoFilterBackend, drf_filters.SearchFilter)
    lookup_field = "external_id"
    search_fields = ["name"]

    def get_queryset(self):
        return Facility.objects.filter(is_public=True).select_related()

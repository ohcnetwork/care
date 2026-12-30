from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django_filters import CharFilter, FilterSet
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from pydantic import UUID4, BaseModel
from pydantic.experimental.missing_sentinel import MISSING
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response

from care.emr.api.viewsets.base import EMRModelViewSet
from care.emr.locks.billing import PatientCreateLock
from care.emr.models import Organization, PatientUser, TokenBooking
from care.emr.models.patient import Patient, PatientIdentifier, PatientIdentifierConfig
from care.emr.models.scheduling.token import Token
from care.emr.resources.patient.spec import (
    PatientCreateSpec,
    PatientIdentifierConfigRequest,
    PatientListSpec,
    PatientPartialSpec,
    PatientRetrieveSpec,
    PatientUpdateSpec,
    PatientUserReadSpec,
    validate_identifier_config,
)
from care.emr.resources.patient_identifier.default_expression_evaluator import (
    evaluate_patient_instance_default_values,
)
from care.emr.resources.scheduling.slot.spec import TokenBookingReadSpec
from care.emr.resources.scheduling.token.spec import TokenRetrieveSpec
from care.emr.resources.tag.config_spec import TagResource, TagSetRequest
from care.emr.tagging.base import PatientFacilityTagManager, PatientInstanceTagManager
from care.facility.models.facility import Facility
from care.security.authorization import AuthorizationController
from care.security.models import RoleModel
from care.users.models import User
from care.utils.lock import ObjectLocked
from care.utils.shortcuts import get_object_or_404


class PatientUserListSpec(BaseModel):
    results: list[PatientUserReadSpec]


class PatientFilters(FilterSet):
    name = CharFilter(field_name="name", lookup_expr="icontains")
    phone_number = CharFilter(field_name="phone_number", lookup_expr="iexact")


class PatientViewSet(EMRModelViewSet):
    database_model = Patient
    pydantic_model = PatientCreateSpec
    pydantic_read_model = PatientListSpec
    pydantic_update_model = PatientUpdateSpec
    pydantic_retrieve_model = PatientRetrieveSpec
    filterset_class = PatientFilters
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    ordering_fields = ["created_date", "modified_date"]

    def authorize_update(self, request_obj, model_instance):
        if not AuthorizationController.call(
            "can_write_patient_obj", self.request.user, model_instance
        ):
            raise PermissionDenied("Cannot Update Patient")

    def authorize_create(self, request_obj):
        if not AuthorizationController.call("can_create_patient", self.request.user):
            raise PermissionDenied("Cannot Create Patient")

    def authorize_destroy(self, instance):
        if not self.request.user.is_superuser:
            raise PermissionDenied("Cannot delete patient")

    def validate_data(self, instance, model_obj=None):
        dob = (
            instance.date_of_birth
            if instance.date_of_birth is not MISSING
            else (model_obj and model_obj.date_of_birth)
        )
        deceased = (
            instance.deceased_datetime
            if instance.deceased_datetime is not MISSING
            else (model_obj and model_obj.deceased_datetime)
        )

        if dob and deceased and dob > deceased.date():
            raise ValidationError("Date of birth cannot be after the date of death")

        age = (
            instance.age
            if instance.age is not MISSING
            else (
                model_obj
                and model_obj.year_of_birth
                and timezone.now().year - model_obj.year_of_birth
            )
        )

        if age is not None and deceased:
            calculated_birth_year = timezone.now().year - age
            if calculated_birth_year > deceased.year:
                raise ValidationError("Year of birth cannot be after the year of death")

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .select_related("created_by", "updated_by", "geo_organization")
        )
        if self.action != "list":
            if settings.PATIENT_GLOBAL_EDIT_ACCESS_ENABLED:
                return qs.filter(external_id=self.kwargs.get("external_id"))
            patient = get_object_or_404(
                Patient, external_id=self.kwargs.get("external_id")
            )
            if AuthorizationController.call(
                "can_view_clinical_data", self.request.user, patient
            ):
                return qs.filter(external_id=self.kwargs.get("external_id"))

        if self.request.GET.get("organization"):
            geo_organization = get_object_or_404(
                Organization,
                external_id=self.request.GET["organization"],
            )
            qs = qs.filter(organization_cache__overlap=[geo_organization.id])
        return AuthorizationController.call(
            "get_filtered_patients", qs, self.request.user
        )

    def perform_create(self, instance):
        identifiers = instance._identifiers  # noqa: SLF001
        lock = PatientCreateLock()
        try:
            lock.acquire()
        except ObjectLocked as e:
            raise ValidationError(
                "Patient creation failed, try again after a while"
            ) from e
        try:
            with transaction.atomic():
                super().perform_create(instance)
                for identifier in identifiers:
                    config = get_object_or_404(
                        PatientIdentifierConfig,
                        external_id=identifier.config,
                        facility__isnull=True,
                    )
                    if config.config.get("auto_maintained"):
                        continue
                    PatientIdentifier.objects.create(
                        patient=instance,
                        config=config,
                        value=identifier.value,
                    )
                evaluate_patient_instance_default_values(instance)

                instance.build_instance_identifiers()
                instance.save()
                tag_manager = PatientInstanceTagManager()
                tag_manager.set_tags(
                    TagResource.patient,
                    instance,
                    instance._tags,  # noqa: SLF001
                    self.request.user,
                )
            transaction.on_commit(lock.release)
        except Exception:
            lock.release()
            raise

    def perform_update(self, instance):
        identifiers = instance._identifiers  # noqa: SLF001
        with transaction.atomic():
            super().perform_update(instance)
            for identifier in identifiers:
                config = get_object_or_404(
                    PatientIdentifierConfig,
                    external_id=identifier.config,
                    facility__isnull=True,
                )
                if config.config.get("auto_maintained"):
                    continue
                identifier_obj = PatientIdentifier.objects.filter(
                    patient=instance,
                    config=config,
                ).first()
                if identifier_obj:
                    if not identifier.value:
                        identifier_obj.delete()
                else:
                    identifier_obj = PatientIdentifier(
                        patient=instance,
                        config=get_object_or_404(
                            PatientIdentifierConfig, external_id=identifier.config
                        ),
                    )
                if identifier.value:
                    identifier_obj.value = identifier.value
                    identifier_obj.save()
            instance.build_instance_identifiers()
            instance.save()

    class SearchRequestSpec(BaseModel):
        phone_number: str | None = None  # Old Identifier
        config: UUID4 | None = None
        value: str | None = None
        facility: UUID4 | None = None
        page_size: int = 100

    @extend_schema(
        request=SearchRequestSpec,
    )
    @action(detail=False, methods=["POST"])
    def search(self, request, *args, **kwargs):
        request_data = self.SearchRequestSpec(**request.data)
        max_page_size = 100
        page_size = min(max_page_size, request_data.page_size)
        partial = False
        if not request_data.phone_number and not request_data.config:
            raise ValidationError("Either phone number or config is required")
        if request_data.phone_number:
            queryset = Patient.objects.filter(phone_number=request_data.phone_number)
            partial = True
        else:
            config_queryset = PatientIdentifierConfig.objects.filter(
                external_id=request_data.config
            )

            config = config_queryset.first()
            if not config:
                raise ValidationError("Config not found")

            # Check Permission in facility
            if config.facility and not AuthorizationController.call(
                "can_list_facility_patient_identifier_config",
                self.request.user,
                config.facility,
            ):
                raise PermissionDenied(
                    "Cannot search for patient identifier configs in this facility"
                )

            partial_search = config.config.get("retrieve_config", {}).get(
                "retrieve_partial_search", False
            )
            if not request_data.value:
                raise ValidationError("Value is required")
            if partial_search:
                terms = request_data.value.split()
                query = Q()
                for term in terms:
                    query &= Q(value__icontains=term)
                identifier_queryset = PatientIdentifier.objects.filter(
                    query,
                    config=config,
                )[:page_size]
            else:
                identifier_queryset = PatientIdentifier.objects.filter(
                    config=config,
                    value__exact=request_data.value,
                )

            queryset = Patient.objects.filter(
                id__in=identifier_queryset.values("patient_id")
            )

            if config.config.get("retrieve_config", {}).get(
                "retrieve_with_year_of_birth"
            ):
                partial = True

        queryset = queryset.order_by("-created_date")[:page_size]
        if partial:
            data = [PatientPartialSpec.serialize(obj).to_json() for obj in queryset]
            return Response({"partial": True, "results": data})
        data = [PatientRetrieveSpec.serialize(obj).to_json() for obj in queryset]
        return Response({"partial": False, "results": data})

    class SearchRetrieveRequestSpec(BaseModel):
        phone_number: str
        year_of_birth: int
        partial_id: str

    @extend_schema(
        request=SearchRetrieveRequestSpec, responses={200: PatientRetrieveSpec}
    )
    @action(detail=False, methods=["POST"])
    def search_retrieve(self, request, *args, **kwargs):
        request_data = self.SearchRetrieveRequestSpec(**request.data)
        queryset = Patient.objects.filter(phone_number=request_data.phone_number)
        queryset = queryset.filter(year_of_birth=request_data.year_of_birth)
        for patient in queryset:
            if str(patient.external_id)[:5] == request_data.partial_id:
                context = self.get_serializer_retrieve_context()
                return Response(
                    PatientRetrieveSpec.serialize(
                        patient, self.request.user, **context
                    ).to_json()
                )
        raise PermissionDenied("No valid patients found")

    @extend_schema(responses={200: PatientUserListSpec})
    @action(detail=True, methods=["GET"])
    def get_users(self, request, *args, **kwargs):
        patient = self.get_object()
        patient_users = PatientUser.objects.filter(patient=patient).select_related(
            "user", "role"
        )
        data = [
            PatientUserReadSpec.serialize(patient_user).to_json()
            for patient_user in patient_users
        ]
        return Response({"results": data})

    class PatientUserCreateSpec(BaseModel):
        user: UUID4
        role: UUID4

    @extend_schema(request=PatientUserCreateSpec, responses={200: PatientUserReadSpec})
    @action(detail=True, methods=["POST"])
    def add_user(self, request, *args, **kwargs):
        request_data = self.PatientUserCreateSpec(**self.request.data)
        user = get_object_or_404(User, external_id=request_data.user)
        role = get_object_or_404(RoleModel, external_id=request_data.role)
        patient = self.get_object()
        self.authorize_update({}, patient)
        if PatientUser.objects.filter(user=user, patient=patient).exists():
            raise ValidationError("User already exists")
        patient_user = PatientUser.objects.create(user=user, patient=patient, role=role)
        return Response(PatientUserReadSpec.serialize(patient_user).to_json())

    class PatientUserDeleteSpec(BaseModel):
        user: UUID4

    @extend_schema(request=PatientUserDeleteSpec, responses={200: {}})
    @action(detail=True, methods=["POST"])
    def delete_user(self, request, *args, **kwargs):
        request_data = self.PatientUserDeleteSpec(**self.request.data)
        user = get_object_or_404(User, external_id=request_data.user)
        patient = self.get_object()
        self.authorize_update({}, patient)
        if not PatientUser.objects.filter(user=user, patient=patient).exists():
            raise ValidationError("User does not exist")
        PatientUser.objects.filter(user=user, patient=patient).delete()
        patient.save()
        return Response({})

    @action(detail=True, methods=["GET"])
    def get_appointments(self, request, *args, **kwargs):
        from care.emr.api.viewsets.scheduling.booking import TokenBookingFilters

        facility = self.request.GET.get("facility", None)
        queryset = TokenBooking.objects.all().order_by("-token_slot__start_datetime")

        filter_class = TokenBookingFilters(self.request.GET, queryset=queryset)
        queryset = filter_class.qs

        if facility:
            facility = get_object_or_404(Facility, external_id=facility)
            if not AuthorizationController.call(
                "can_list_booking_on_facility", self.request.user, facility
            ):
                raise PermissionDenied("Cannot list bookings")
            patient = get_object_or_404(
                Patient.objects.only("id"), external_id=self.kwargs[self.lookup_field]
            )
            queryset = queryset.filter(
                token_slot__resource__facility=facility, patient=patient
            )
        else:
            queryset = queryset.filter(patient=self.get_object())

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        if page is not None:
            data = [TokenBookingReadSpec.serialize(obj).to_json() for obj in page]
            return paginator.get_paginated_response(data)
        data = [TokenBookingReadSpec.serialize(obj).to_json() for obj in queryset]
        return Response(data)

    @action(detail=True, methods=["GET"])
    def get_tokens(self, request, *args, **kwargs):
        from care.emr.api.viewsets.scheduling.token import TokenFilters

        facility = self.request.GET.get("facility", None)
        queryset = Token.objects.all().order_by("-created_date")

        filter_class = TokenFilters(self.request.GET, queryset=queryset)
        queryset = filter_class.qs

        if facility:
            facility = get_object_or_404(Facility, external_id=facility)
            if not AuthorizationController.call(
                "can_list_token_on_facility", self.request.user, facility
            ):
                raise PermissionDenied("Cannot list tokens")
            patient = get_object_or_404(
                Patient.objects.only("id"), external_id=self.kwargs[self.lookup_field]
            )
            queryset = queryset.filter(facility=facility, patient=patient)
        else:
            queryset = queryset.filter(patient=self.get_object())

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        if page is not None:
            data = [TokenRetrieveSpec.serialize(obj).to_json() for obj in page]
            return paginator.get_paginated_response(data)
        data = [TokenRetrieveSpec.serialize(obj).to_json() for obj in queryset]
        return Response(data)

    @extend_schema(
        request=PatientIdentifierConfigRequest, responses={200: PatientRetrieveSpec}
    )
    @action(detail=True, methods=["POST"])
    def update_identifier(self, request, *args, **kwargs):
        request_data = PatientIdentifierConfigRequest(**self.request.data)
        patient = self.get_object()
        self.authorize_update({}, patient)
        request_config = get_object_or_404(
            PatientIdentifierConfig, external_id=request_data.config
        )
        if request_config.config.get("auto_maintained"):
            raise ValidationError("Cannot update auto maintained identifier")
        # TODO: Check Facility Authz
        value = request_data.value
        if not value and request_config.config["required"]:
            raise ValidationError("Value is required")
        if value:
            validate_identifier_config(
                {"config": request_config.config, "id": request_config.external_id},
                value,
            )

        patient_identifier = PatientIdentifier.objects.filter(
            patient=patient, config=request_config
        ).first()
        if patient_identifier and not value:
            patient_identifier.delete()
        if not patient_identifier:
            patient_identifier = PatientIdentifier.objects.create(
                patient=patient, config=request_config, value=value
            )
        patient_identifier.value = value
        if request_config.facility:
            patient_identifier.facility = request_config.facility
        patient_identifier.save()
        if request_config.facility:
            patient.build_facility_identifiers(request_config.facility.id)
        else:
            patient.build_instance_identifiers()
        patient.save()
        # TODO : Retrieve will not send the facility identifiers
        return Response(PatientRetrieveSpec.serialize(patient).to_json())

    class PatientTagRequest(BaseModel):
        tags: list[TagSetRequest]
        facility: UUID4 | None = None

    @extend_schema(request=PatientTagRequest)
    @action(detail=True, methods=["POST"])
    def set_instance_tags(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        tag_request = self.PatientTagRequest.model_validate(request.data)
        tag_manager = PatientInstanceTagManager()
        tag_manager.set_tags(
            TagResource.patient,
            instance,
            tag_request.tags,
            self.request.user,
        )
        return self.retrieve(request, *args, **kwargs)

    @extend_schema(request=PatientTagRequest)
    @action(detail=True, methods=["POST"])
    def remove_instance_tags(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        tag_request = self.PatientTagRequest.model_validate(request.data)
        tag_manager = PatientInstanceTagManager()
        tag_manager.unset_tags(
            TagResource.patient,
            instance,
            tag_request.tags,
            request.user,
        )
        return self.retrieve(request, *args, **kwargs)

    @extend_schema(request=PatientTagRequest)
    @action(detail=True, methods=["POST"])
    def set_facility_tags(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        tag_request = self.PatientTagRequest.model_validate(request.data)
        tag_manager = PatientFacilityTagManager(tag_request.facility)
        tag_manager.set_tags(
            TagResource.patient,
            instance,
            tag_request.tags,
            self.request.user,
        )
        return self.retrieve(request, *args, **kwargs)

    @extend_schema(request=PatientTagRequest)
    @action(detail=True, methods=["POST"])
    def remove_facility_tags(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update({}, instance)
        tag_request = self.PatientTagRequest.model_validate(request.data)
        tag_manager = PatientFacilityTagManager(tag_request.facility)
        tag_manager.unset_tags(
            TagResource.patient,
            instance,
            tag_request.tags,
            request.user,
        )
        return self.retrieve(request, *args, **kwargs)

    def get_serializer_retrieve_context(self):
        return self.get_serializer_list_context()

    def get_serializer_list_context(self):
        facility = getattr(self.request, "data", {}).get("facility") or getattr(
            self.request, "GET", {}
        ).get("facility")
        if facility:
            facility = get_object_or_404(Facility, external_id=facility)
            if not AuthorizationController.call(
                "can_list_facility_tag_config", self.request.user, facility
            ):
                raise PermissionDenied("Cannot view facility tags")
        return {"facility": facility}

    @action(detail=True, methods=["POST"])
    def resurrect(self, request, *args, **kwargs):
        if not self.request.user.is_superuser:
            raise PermissionDenied(
                "User does not have permission to resurrect this patient"
            )
        instance = self.get_object()
        if instance.deceased_datetime is not None:
            instance.deceased_datetime = None
            instance.save(update_fields=["deceased_datetime", "modified_date"])
        return self.retrieve(request, *args, **kwargs)

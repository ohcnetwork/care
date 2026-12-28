from uuid import UUID

from django.db import IntegrityError, transaction
from django_filters import rest_framework as filters
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from pydantic import UUID4, BaseModel
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response

from care.emr.api.viewsets.base import (
    EMRBaseViewSet,
    EMRCreateMixin,
    EMRDestroyMixin,
    EMRListMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
)
from care.emr.models.consent import Consent
from care.emr.models.detected_issue import (
    DetectedIssue,
    DetectedIssueMitigation,
    DetectedIssueResource,
)
from care.emr.models.encounter import Encounter
from care.emr.models.file_upload import FileUpload
from care.emr.models.patient import Patient
from care.emr.resources.detected_issue.spec import (
    DetectedIssueCreateSpec,
    DetectedIssueListSpec,
    DetectedIssueMitigationCreateSpec,
    DetectedIssueMitigationReadSpec,
    DetectedIssueMitigationUpdateSpec,
    DetectedIssueResolvedResourceSpec,
    DetectedIssueResourceCreateSpec,
    DetectedIssueResourceLookupRequest,
    DetectedIssueResourceLookupResponse,
    DetectedIssueResourceReadSpec,
    DetectedIssueRetrieveSpec,
    DetectedIssueUpdateSpec,
)
from care.emr.utils.resource_reference import get_resource_handler
from care.security.authorization import AuthorizationController
from care.utils.filters.multiselect import MultiSelectFilter
from care.utils.shortcuts import get_object_or_404
from care.utils.time_util import care_now


class DetectedIssueScopeSpec(BaseModel):
    encounter: UUID4 | None = None


class DetectedIssueFilters(filters.FilterSet):
    status = MultiSelectFilter(field_name="status")
    category = filters.CharFilter()
    severity = filters.CharFilter()


class DetectedIssueAuthorizationMixin:
    @property
    def patient(self):
        return get_object_or_404(
            Patient, external_id=self.kwargs["patient_external_id"]
        )

    def authorize_encounter(self, encounter, *, write=False):
        operation = "write" if write else "read"
        if not AuthorizationController.call(
            f"can_{operation}_encounter_detected_issue", self.request.user, encounter
        ):
            error = f"Permission denied to {operation} detected issue"
            raise PermissionDenied(error)

    def authorize_issue(self, issue, *, write=False):
        self.authorize_encounter(issue.encounter, write=write)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter(
                "encounter",
                type=OpenApiTypes.UUID,
                required=True,
                description="Encounter whose detected issues are listed",
            )
        ]
    ),
    create=extend_schema(responses={200: DetectedIssueRetrieveSpec}),
    update=extend_schema(responses={200: DetectedIssueRetrieveSpec}),
    partial_update=extend_schema(responses={200: DetectedIssueRetrieveSpec}),
)
class DetectedIssueViewSet(
    DetectedIssueAuthorizationMixin,
    EMRCreateMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRListMixin,
    EMRDestroyMixin,
    EMRBaseViewSet,
):
    database_model = DetectedIssue
    pydantic_model = DetectedIssueCreateSpec
    pydantic_update_model = DetectedIssueUpdateSpec
    pydantic_read_model = DetectedIssueListSpec
    pydantic_retrieve_model = DetectedIssueRetrieveSpec
    filterset_class = DetectedIssueFilters
    filter_backends = [filters.DjangoFilterBackend, OrderingFilter]
    ordering_fields = ["created_date", "modified_date"]

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .filter(patient=self.patient)
            .select_related("patient", "encounter")
        )
        if self.action == "list":
            scope = DetectedIssueScopeSpec.model_validate(
                self.request.query_params.dict()
            )
            if not scope.encounter:
                raise ValidationError(
                    {"encounter": "Detected issues are listed per encounter"}
                )
            encounter = get_object_or_404(
                Encounter, external_id=scope.encounter, patient=self.patient
            )
            self.authorize_encounter(encounter)
            queryset = queryset.filter(encounter=encounter)
        return queryset

    def validate_data(self, instance, model_obj=None):
        if model_obj is None:
            encounter = get_object_or_404(Encounter, external_id=instance.encounter)
            if encounter.patient_id != self.patient.id:
                raise ValidationError("Patient does not match the encounter patient")

    def authorize_create(self, instance):
        self.authorize_issue(instance.de_serialize(), write=True)

    def authorize_retrieve(self, instance):
        self.authorize_issue(instance)

    def authorize_update(self, request_obj, model_instance):
        self.authorize_issue(model_instance, write=True)

    def authorize_destroy(self, instance):
        self.authorize_issue(instance, write=True)

    def perform_create(self, instance):
        instance.patient = self.patient
        with transaction.atomic():
            super().perform_create(instance)
            resource_view = DetectedIssueResourceViewSet()
            resource_view.request = self.request
            resource_view.kwargs = {
                **self.kwargs,
                "detected_issue_external_id": str(instance.external_id),
            }
            resource_view.action = "create"
            for resource in instance._initial_resources:  # noqa: SLF001
                resource_view.handle_create(resource.to_json())

    @extend_schema(
        request=DetectedIssueResourceLookupRequest,
        responses={200: DetectedIssueResourceLookupResponse},
    )
    @action(detail=False, methods=["POST"])
    def by_resources(self, request, *args, **kwargs):
        request_data = DetectedIssueResourceLookupRequest.model_validate(request.data)
        encounter = get_object_or_404(
            Encounter, external_id=request_data.encounter, patient=self.patient
        )
        self.authorize_encounter(encounter)
        issue_ids = list(
            DetectedIssueResource.objects.filter(
                resource_type=request_data.resource_type.value,
                resource_id__in=request_data.resource_ids,
            )
            .values_list("detected_issue_id", flat=True)
            .distinct()
        )
        queryset = self.filter_queryset(
            DetectedIssue.objects.filter(encounter=encounter, id__in=issue_ids)
            .select_related("patient", "encounter")
            .prefetch_related("resources", "mitigation")
            .order_by("-created_date")
        )
        return Response(
            {"results": [self.serialize_retrieve(issue) for issue in queryset]}
        )


class DetectedIssueChildMixin(DetectedIssueAuthorizationMixin):
    @property
    def detected_issue(self):
        return get_object_or_404(
            DetectedIssue.objects.select_related("patient", "encounter"),
            external_id=self.kwargs["detected_issue_external_id"],
            patient=self.patient,
        )


class DetectedIssueMitigationViewSet(
    DetectedIssueChildMixin,
    EMRCreateMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRListMixin,
    EMRBaseViewSet,
):
    database_model = DetectedIssueMitigation
    pydantic_model = DetectedIssueMitigationCreateSpec
    pydantic_update_model = DetectedIssueMitigationUpdateSpec
    pydantic_read_model = DetectedIssueMitigationReadSpec

    def get_queryset(self):
        if self.action in ("list", "retrieve"):
            self.authorize_issue(self.detected_issue)
        return (
            super()
            .get_queryset()
            .filter(detected_issue=self.detected_issue)
            .select_related("detected_issue")
            .order_by("id")
        )

    def authorize_create(self, instance):
        self.authorize_issue(self.detected_issue, write=True)

    def perform_create(self, instance):
        instance.detected_issue = self.detected_issue
        super().perform_create(instance)

    def update(self, request, *args, **kwargs):
        request_data = self.pydantic_update_model.model_validate(request.data)
        self.authorize_issue(self.detected_issue, write=True)
        with transaction.atomic():
            instance = get_object_or_404(
                self.get_queryset().select_for_update(of=("self",)),
                external_id=self.kwargs["external_id"],
            )
            if instance.status != request_data.status:
                instance.status = request_data.status
                instance.entered_in_error_by = self.request.user
                instance.entered_in_error_at = care_now()
                instance.updated_by = self.request.user
                instance.save(
                    update_fields=[
                        "status",
                        "entered_in_error_by",
                        "entered_in_error_at",
                        "updated_by",
                        "modified_date",
                    ]
                )
            return Response(self.serialize_retrieve(instance))


class DetectedIssueResourceFilters(filters.FilterSet):
    resource_type = filters.CharFilter()


class DetectedIssueResourceViewSet(
    DetectedIssueChildMixin,
    EMRCreateMixin,
    EMRRetrieveMixin,
    EMRListMixin,
    EMRDestroyMixin,
    EMRBaseViewSet,
):
    database_model = DetectedIssueResource
    pydantic_model = DetectedIssueResourceCreateSpec
    pydantic_read_model = DetectedIssueResourceReadSpec
    filterset_class = DetectedIssueResourceFilters
    filter_backends = [filters.DjangoFilterBackend]

    def get_queryset(self):
        if self.action in ("list", "retrieve", "resolve"):
            self.authorize_issue(self.detected_issue)
        return (
            super()
            .get_queryset()
            .filter(detected_issue=self.detected_issue)
            .select_related("detected_issue", "created_by", "updated_by")
        )

    def validate_data(self, instance, model_obj=None):
        self.authorize_issue(self.detected_issue, write=True)
        handler = get_resource_handler(instance.resource_type.value)
        resource = self.get_resource(instance.resource_type.value, instance.resource_id)
        handler.authorize_read(self.request.user, resource)

    def authorize_destroy(self, instance):
        self.authorize_issue(self.detected_issue, write=True)

    def get_resource(self, resource_type, resource_id):
        resource = get_resource_handler(resource_type).get_object(resource_id)
        if isinstance(resource, FileUpload):
            self.validate_file(resource)
        else:
            self.validate_resource_scope(resource)
        return resource

    def validate_resource_scope(self, resource):
        if resource.patient_id != self.detected_issue.patient_id:
            raise ValidationError(
                "Resource does not belong to the detected issue patient"
            )

    def validate_file(self, resource):
        if not resource.upload_completed or resource.is_archived:
            raise ValidationError("File is not an available file for this patient")
        try:
            associating_id = UUID(resource.associating_id)
        except (ValueError, TypeError, AttributeError) as error:
            raise ValidationError(
                "File is not an available file for this patient"
            ) from error
        if resource.file_type == "patient":
            if associating_id != self.patient.external_id:
                raise ValidationError(
                    "File does not belong to the detected issue patient"
                )
        elif resource.file_type == "encounter":
            encounter = get_object_or_404(Encounter, external_id=associating_id)
            if encounter.patient_id != self.patient.id:
                raise ValidationError("File is not an available file for this issue")
        elif resource.file_type in ("diagnostic_report", "service_request", "referral"):
            self.get_resource(resource.file_type, associating_id)
        elif resource.file_type == "consent":
            consent = get_object_or_404(
                Consent.objects.select_related("encounter"), external_id=associating_id
            )
            if consent.encounter.patient_id != self.patient.id:
                raise ValidationError("File is not an available file for this issue")
        else:
            raise ValidationError("File is not an available file for this patient")

    def perform_create(self, instance):
        instance.detected_issue = self.detected_issue
        try:
            with transaction.atomic():
                super().perform_create(instance)
        except IntegrityError as error:
            raise ValidationError(
                "Resource is already attached to this detected issue"
            ) from error

    @extend_schema(responses=DetectedIssueResolvedResourceSpec)
    @action(detail=True, methods=["GET"])
    def resolve(self, request, *args, **kwargs):
        attachment = self.get_object()
        handler = get_resource_handler(attachment.resource_type)
        resource = self.get_resource(attachment.resource_type, attachment.resource_id)
        handler.authorize_read(self.request.user, resource)
        return Response(
            {
                "resource_type": attachment.resource_type,
                "resource": handler.render(resource),
            }
        )

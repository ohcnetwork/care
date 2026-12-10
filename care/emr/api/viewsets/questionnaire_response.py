import json
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django_filters import rest_framework as filters
from rest_framework.exceptions import PermissionDenied

from care.emr.api.viewsets.base import EMRModelReadOnlyViewSet, EMRUpdateMixin
from care.emr.cdss.events import queue_observation_changes
from care.emr.models import Encounter, Patient
from care.emr.models.organization import Organization
from care.emr.models.questionnaire import Questionnaire, QuestionnaireResponse
from care.emr.resources.observation.spec import ObservationStatus
from care.emr.resources.questionnaire_response.spec import (
    QuestionnaireResponseReadSpec,
    QuestionnaireResponseStatusChoices,
    QuestionnaireResponseUpdate,
)
from care.security.authorization import AuthorizationController
from care.utils.shortcuts import get_object_or_404
from care.utils.time_util import care_now


def _mark_observations_entered_in_error(response_id):
    # Keep the soft-delete filter used by Observation.objects and return the
    # affected codes in the same write so bulk invalidation needs no CDSS read.
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE emr_observation
            SET status = %s
            WHERE questionnaire_response_id = %s AND NOT deleted
            RETURNING encounter_id, main_code::text, is_group, value_type
            """,
            [ObservationStatus.entered_in_error.value, response_id],
        )
        queue_observation_changes(
            (
                (encounter_id, json.loads(main_code), is_group, value_type)
                for encounter_id, main_code, is_group, value_type in cursor
            ),
            using=connection.alias,
        )


class QuestionnaireFilter(filters.UUIDFilter):
    def filter(self, qs, value):
        if value is None:
            return qs
        questionnaire = (
            Questionnaire.objects.only("id").filter(external_id=value).first()
        )
        if not questionnaire:
            return qs.none()
        return qs.filter(
            Q(questionnaire=questionnaire)
            | Q(questionnaire__latest_revision_id=questionnaire.id)
        )


class QuestionnaireRoleFilter(filters.UUIDFilter):
    def filter(self, qs, value):
        if value is None:
            return qs
        role = Organization.objects.only("id").filter(external_id=value).first()
        if not role:
            return qs.none()
        return qs.filter(created_by__role_org_ids__overlap=[role.id])


class QuestionnaireResponseFilters(filters.FilterSet):
    encounter = filters.CharFilter(field_name="encounter__external_id")
    subject_type = filters.CharFilter(field_name="questionnaire__subject_type")
    questionnaire = QuestionnaireFilter()
    questionnaire_slug = filters.CharFilter(field_name="questionnaire__slug")
    form_submission = filters.UUIDFilter(field_name="form_submission__external_id")
    status = filters.CharFilter(field_name="status")
    created_by = filters.UUIDFilter(field_name="created_by__external_id")
    role = QuestionnaireRoleFilter()
    created_date = filters.DateTimeFromToRangeFilter(field_name="created_date")


class QuestionnaireResponseViewSet(EMRModelReadOnlyViewSet, EMRUpdateMixin):
    database_model = QuestionnaireResponse
    pydantic_model = QuestionnaireResponseReadSpec
    pydantic_read_model = QuestionnaireResponseReadSpec
    pydantic_update_model = QuestionnaireResponseUpdate
    filterset_class = QuestionnaireResponseFilters
    filter_backends = [filters.DjangoFilterBackend]

    def authorize_update(self, request_obj, model_instance):
        if (
            model_instance.status
            == QuestionnaireResponseStatusChoices.entered_in_error.value
        ):
            raise PermissionDenied("Questionnaire Response cannot be edited")
        if self.request.user.is_superuser:
            return True
        if care_now() > model_instance.created_date + timedelta(
            minutes=settings.QUESTIONNAIRE_ERRORED_TIME_LIMIT_MINUTES
        ):
            raise PermissionDenied("Questionnaire Response cannot be edited")
        if model_instance.encounter and not AuthorizationController.call(
            "can_submit_encounter_questionnaire_obj",
            self.request.user,
            model_instance.encounter,
        ):
            raise PermissionDenied(
                "Permission Denied to update encounter questionnaire"
            )
        if not model_instance.encounter and not AuthorizationController.call(
            "can_submit_questionnaire_patient_obj",
            self.request.user,
            model_instance.patient,
        ):
            raise PermissionDenied("Permission Denied to update patient questionnaire")

        return super().authorize_update(request_obj, model_instance)

    def perform_update(self, instance):
        with transaction.atomic():
            old_obj = QuestionnaireResponse.objects.get(id=instance.id)
            if (
                old_obj.status != instance.status
                and instance.status
                == QuestionnaireResponseStatusChoices.entered_in_error.value
            ):
                _mark_observations_entered_in_error(instance.pk)
            super().perform_update(instance)

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .filter(
                patient__external_id=self.kwargs["patient_external_id"],
            )
            .order_by("-created_date")
            .select_related("questionnaire", "encounter")
        )
        patient = None
        encounter = None
        if self.action == "list":
            patient = get_object_or_404(
                Patient, external_id=self.kwargs["patient_external_id"]
            )
            if "encounter" in self.request.GET:
                encounter = get_object_or_404(
                    Encounter, external_id=self.request.GET["encounter"]
                )
        else:
            obj = get_object_or_404(
                QuestionnaireResponse, external_id=self.kwargs["external_id"]
            )
            patient = obj.patient
            encounter = obj.encounter
        if encounter:
            allowed = AuthorizationController.call(
                "can_view_clinical_data", self.request.user, patient
            ) or AuthorizationController.call(
                "can_view_encounter_clinical_data", self.request.user, encounter
            )
        else:
            allowed = AuthorizationController.call(
                "can_view_patient_questionnaire_responses", self.request.user, patient
            )
        if not allowed:
            raise PermissionDenied(
                "You do not have permission to view questionnaire responses"
            )
        if "questionnaire_slugs" in self.request.GET:
            questionnaire_slugs = self.request.GET.get("questionnaire_slugs").split(",")
            queryset = queryset.filter(questionnaire__slug__in=questionnaire_slugs)
        if "only_unstructured" in self.request.GET:
            queryset = queryset.filter(structured_response_type__isnull=True)
        return queryset

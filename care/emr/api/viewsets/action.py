from django_filters import UUIDFilter
from django_filters import rest_framework as filters
from pydantic.experimental.missing_sentinel import MISSING
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from care.action_evaluator.base import ActionEvaluator
from care.emr.api.viewsets.base import (
    EMRBaseViewSet,
    EMRCreateMixin,
    EMRDestroyMixin,
    EMRListMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRUpsertMixin,
)
from care.emr.models.action import Action
from care.emr.registries.actions.context import ActionContextRegistry
from care.emr.registries.actions.field import ActionFieldRegistry
from care.emr.registries.actions.instruction import ActionInstructionRegistry
from care.emr.resources.action.spec import (
    ActionConfigurationReadSpec,
    ActionConfigurationRetrieveSpec,
    ActionConfigurationUpdateSpec,
    ActionConfigurationWriteSpec,
)
from care.facility.models import Facility
from care.security.authorization.base import AuthorizationController
from care.utils.shortcuts import get_object_or_404

local_cache = {"contexts": {}, "instructions": {}, "fields": {}}


class ActionConfigurationFilters(filters.FilterSet):
    facility = UUIDFilter(field_name="facility__external_id")


class ActionConfigurationViewSet(
    EMRCreateMixin,
    EMRRetrieveMixin,
    EMRUpdateMixin,
    EMRListMixin,
    EMRDestroyMixin,
    EMRBaseViewSet,
    EMRUpsertMixin,
):
    database_model = Action
    pydantic_model = ActionConfigurationWriteSpec
    pydantic_update_model = ActionConfigurationUpdateSpec
    pydantic_read_model = ActionConfigurationReadSpec
    pydantic_retrieve_model = ActionConfigurationRetrieveSpec
    filterset_class = ActionConfigurationFilters
    filter_backends = [filters.DjangoFilterBackend]

    def _authorize_actions(self, actions):
        for configured_action in actions:
            ActionEvaluator.authorize(
                self.request, self.request.user, configured_action
            )

    def authorize_create(self, instance):
        if instance.facility:
            facility = get_object_or_404(Facility, external_id=instance.facility)
            if not AuthorizationController.call(
                "can_write_facility_action_configuration",
                self.request.user,
                facility,
            ):
                raise PermissionDenied(
                    "You are not authorized to create an action configuration with a facility"
                )
        if not instance.facility and not self.request.user.is_superuser:
            raise PermissionDenied(
                "You are not authorized to create an action configuration without a facility"
            )
        self._authorize_actions(instance.actions)
        return super().authorize_create(instance)

    def authorize_update(self, request_obj, model_instance):
        if model_instance.facility and not AuthorizationController.call(
            "can_write_facility_action_configuration",
            self.request.user,
            model_instance.facility,
        ):
            raise PermissionDenied(
                "You are not authorized to update an action configuration with a facility"
            )
        if not model_instance.facility and not self.request.user.is_superuser:
            raise PermissionDenied(
                "You are not authorized to update an action configuration without a facility"
            )
        if request_obj is not None and request_obj.actions is not MISSING:
            self._authorize_actions(request_obj.actions)
        return super().authorize_update(request_obj, model_instance)

    def authorize_destroy(self, instance):
        self.authorize_update(None, instance)

    def get_queryset(self):
        return super().get_queryset()

    @action(detail=False, methods=["GET"])
    def contexts(self, request, *args, **kwargs):
        if not local_cache["contexts"]:
            local_cache["contexts"] = ActionContextRegistry.render_all_contexts()
        return Response({"contexts": local_cache["contexts"]})

    @action(detail=False, methods=["GET"])
    def instructions(self, request, *args, **kwargs):
        if not local_cache["instructions"]:
            local_cache["instructions"] = (
                ActionInstructionRegistry.render_all_instructions()
            )
        return Response({"instructions": local_cache["instructions"]})

    @action(detail=False, methods=["GET"])
    def fields(self, request, *args, **kwargs):
        if not local_cache["fields"]:
            local_cache["fields"] = ActionFieldRegistry.render_all_fields()
        return Response({"fields": local_cache["fields"]})

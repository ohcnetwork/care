from collections import defaultdict

from django.db import DEFAULT_DB_ALIAS, transaction
from django.db.models.signals import post_init, post_save, pre_save
from django.dispatch import receiver
from pydantic import ValidationError

from care.emr.cdss.base import CodeIdentity, ResourceCode, ResourceType
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.observation import Observation

OBSERVATION_VALUE_TYPES = {"quantity", "integer", "decimal"}
EVENT_FIELDS = {
    Observation: ("encounter_id", "main_code", "is_group", "value_type"),
    MedicationRequest: ("encounter_id", "medication"),
}
EVALUATION_FIELDS = {
    Observation: {
        "status",
        "effective_datetime",
        "value",
        "patient",
        "deleted",
        "encounter",
    },
    MedicationRequest: {"status", "do_not_perform", "patient", "deleted", "encounter"},
}
PREVIOUS_EVENT_ATTRIBUTE = "_cdss_previous_event_fields"


def _coded_event(encounter_id, resource_type, coding):
    if encounter_id is None or not isinstance(coding, dict) or not coding:
        return None
    try:
        identity = CodeIdentity(system=coding.get("system"), code=coding.get("code"))
    except ValidationError:
        return None
    return encounter_id, ResourceCode(resource_type, identity.system, identity.code)


def _observation_event(encounter_id, main_code, is_group, value_type):
    if is_group or value_type not in OBSERVATION_VALUE_TYPES:
        return None
    return _coded_event(encounter_id, ResourceType.OBSERVATION, main_code)


def _event_key(model, data):
    if any(field not in data for field in EVENT_FIELDS[model]):
        return None
    if model is Observation:
        return _observation_event(**data)
    return _coded_event(
        data["encounter_id"], ResourceType.MEDICATION_REQUEST, data["medication"]
    )


def _publish_event(encounter_id, codes):
    from care.emr.cdss.service import has_matching_rules
    from care.emr.tasks.cdss import evaluate_cdss_event

    if has_matching_rules(codes):
        evaluate_cdss_event.apply_async(
            args=(
                encounter_id,
                [(key.resource_type.value, key.system, key.code) for key in codes],
            ),
            retry=False,
        )


def _queue_events(events, using):
    by_encounter = defaultdict(set)
    for event in events:
        if event is not None:
            encounter_id, code = event
            by_encounter[encounter_id].add(code)

    for encounter_id, codes in by_encounter.items():
        transaction.on_commit(
            lambda encounter_id=encounter_id, codes=frozenset(codes): _publish_event(
                encounter_id, codes
            ),
            using=using,
            robust=True,
        )


def queue_observation_events(observations, *, using=DEFAULT_DB_ALIAS):
    """Dispatch affected numeric observation codes for a bulk write."""
    _queue_events(
        (
            _event_key(Observation, _read_fields(Observation, obs))
            for obs in observations
        ),
        using,
    )


def queue_observation_changes(changes, *, using=DEFAULT_DB_ALIAS):
    """Dispatch routing fields returned by a bulk observation update."""
    _queue_events((_observation_event(*change) for change in changes), using)


def _read_fields(model, instance):
    # Deferred model descriptors would issue a query. Keep only loaded fields
    # and copy codings so in-place JSON edits do not change the prior snapshot.
    fields = {}
    for field in EVENT_FIELDS[model]:
        if field in instance.__dict__:
            value = instance.__dict__[field]
            fields[field] = value.copy() if isinstance(value, dict) else value
    return fields


def _updates_clinical_fields(model, update_fields):
    if update_fields is None:
        return True
    relevant_fields = EVALUATION_FIELDS[model].union(EVENT_FIELDS[model])
    return any(
        field in relevant_fields or field.removesuffix("_id") in relevant_fields
        for field in update_fields
    )


@receiver(post_init, sender=Observation)
@receiver(post_init, sender=MedicationRequest)
def remember_loaded_cdss_fields(sender, instance, **kwargs):
    instance.__dict__[PREVIOUS_EVENT_ATTRIBUTE] = _read_fields(sender, instance)


@receiver(pre_save, sender=Observation)
@receiver(pre_save, sender=MedicationRequest)
def discard_unsaved_cdss_fields(sender, instance, **kwargs):
    # post_init also runs for manually constructed instances, whose initial
    # values are not a snapshot of a row even when a primary key was supplied.
    if instance._state.adding:  # noqa: SLF001
        instance.__dict__.pop(PREVIOUS_EVENT_ATTRIBUTE, None)


@receiver(post_save, sender=Observation)
@receiver(post_save, sender=MedicationRequest)
def queue_saved_cdss_event(
    sender, instance, using, raw, created, update_fields, **kwargs
):
    if raw or not _updates_clinical_fields(sender, update_fields):
        return
    previous = instance.__dict__.get(PREVIOUS_EVENT_ATTRIBUTE, {})
    current = _read_fields(sender, instance)
    if update_fields is not None:
        current = previous | {
            field: value
            for field, value in current.items()
            if field in update_fields or field.removesuffix("_id") in update_fields
        }
    instance.__dict__[PREVIOUS_EVENT_ATTRIBUTE] = current
    # Removing or replacing the newest observation can reveal an earlier match.
    old_event = None if created else _event_key(sender, previous)
    _queue_events((old_event, _event_key(sender, current)), using)

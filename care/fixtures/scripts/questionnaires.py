"""Questionnaires, revisions, workspaces, terminology and resource observations."""

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from django.db import IntegrityError, transaction

from care.emr.models.device import Device
from care.emr.models.questionnaire import Questionnaire
from care.emr.resources.common import Coding
from care.emr.resources.questionnaire.spec import QuestionnaireCreateSpec
from care.emr.resources.questionnaire.utils import validate_questionnaire_response
from care.emr.resources.questionnaire_response.spec import QuestionnaireSubmitResult
from care.fixtures.scripts.cohort import stable_id
from care.fixtures.scripts.network import attending_clinician

# Published LOINC term for the room environmental reading on each readiness form.
# https://loinc.org/60832-3/
ROOM_TEMPERATURE = {
    "system": "http://loinc.org",
    "code": "60832-3",
    "display": "Room temperature",
}


def question(form, link, label, kind="text", **options):
    question_id = uuid5(
        NAMESPACE_URL, f"https://example.invalid/care/fixtures/questions/{form}/{link}"
    )
    return dict(id=str(question_id), link_id=link, text=label, type=kind, **options)


def form(
    base, site, slug, title, subject, items, scope="facility", team=None, actions=()
):
    facility = base.facilities[site] if site is not None else None
    fields = {
        "auth_context": scope,
        "slug": slug,
        "title": title,
        "subject_type": subject,
        "version": "1.0",
        "status": "active",
        "description": title + ".",
        "questions": items,
        "actions": list(actions),
    }
    # Live editing checks codes against the deployment's FHIR terminology server.
    # The fixture has one fixed published code and can install before a network is available.
    validation_questions = []
    for item in items:
        check = item.copy()
        if check.get("code") == ROOM_TEMPERATURE:
            Coding.model_validate(check.pop("code"))
        validation_questions.append(check)
    QuestionnaireCreateSpec(
        **(fields | {"questions": validation_questions}),
        facility=facility.external_id if facility else None,
        facility_organization=team.external_id if team else None,
    )
    fields["questions_hash"] = hashlib.sha256(
        json.dumps(items, sort_keys=True).encode()
    ).hexdigest()
    record = base.put(
        "emr.Questionnaire",
        f"form-{site}-{scope}-{slug}",
        **fields,
        facility=facility,
        facility_organization=team,
        created_by=base.staff[0],
        updated_by=base.staff[0],
    )
    if facility:
        record.sync_facility_org_cache()
    return record


def answers(record, values):
    responses = [
        {"question_id": q["id"], "values": [{"value": str(values[q["link_id"]])}]}
        for q in record.questions
        if q["link_id"] in values
    ]
    result = validate_questionnaire_response(
        record, [QuestionnaireSubmitResult(**r) for r in responses]
    )
    return {
        "questionnaire": record,
        "revision": record.internal_revision,
        "responses": responses,
        "cleaned_response": result.cleaned_response,
        "structured_response_type": "",
    }


def encounter_workspace():
    def column(span, *widgets):
        return {"span": span, "widgets": [{"type": kind} for kind in widgets]}

    return {
        "schema_version": 2,
        "pages": [
            {
                "key": "handover",
                "kind": "custom",
                "title": "Visit and handover",
                "icon": "stethoscope",
                "columns": [
                    column(
                        8,
                        "vitals",
                        "diagnosis",
                        "questionnaire_responses",
                        "service_requests",
                    ),
                    column(4, "quick_actions", "care_team", "draft_forms"),
                ],
            },
            *[
                {"kind": "system", "key": name}
                for name in (
                    "detected_issues",
                    "referrals",
                    "responses",
                    "observations",
                    "immunizations",
                    "medicines",
                    "notes",
                    "service_requests",
                    "diagnostic_reports",
                    "files",
                    "updates",
                    "devices",
                    "consents",
                    "plots",
                )
            ],
        ],
        "history_pages": [
            {"kind": "system", "key": name}
            for name in (
                "procedures",
                "immunizations",
                "responses",
                "diagnoses",
                "symptoms",
                "diagnostic_reports",
                "allergies",
                "medications",
            )
        ],
    }


def load_questionnaires(base):
    actor = base.staff[0]
    audit = {"created_by": actor, "updated_by": actor}
    choices = ["Phone", "In person", "Patient portal"]
    q = question
    review = [
        q(
            "visit",
            "reason",
            "What brings the patient here today?",
            required=True,
            templates=[
                {
                    "name": "Specialist review",
                    "content": "Review outstanding findings with the receiving team.",
                },
                {
                    "name": "Follow-up",
                    "content": "Review symptoms since the last visit and confirm follow-up plans.",
                },
            ],
        ),
        q(
            "visit",
            "contact",
            "Preferred follow-up channel",
            "choice",
            answer_option=[{"value": opt} for opt in choices],
        ),
        q(
            "visit",
            "callback",
            "Does the coordinator need to call back?",
            "boolean",
            required=True,
        ),
        q(
            "visit",
            "window",
            "Best time to reach the patient",
            "string",
            enable_when=[
                {"question": "callback", "operator": "equals", "answer": True}
            ],
            enable_behavior="all",
            disabled_display="hidden",
        ),
    ]
    patient_questions = [
        q(
            "patient",
            "contact",
            "Preferred way to receive updates",
            "choice",
            answer_option=[{"value": opt} for opt in choices],
            required=True,
        ),
        q("patient", "language", "Preferred language for discussions", "string"),
    ]
    intake = form(
        base,
        None,
        "contact-preferences",
        "Patient contact preferences",
        "patient",
        patient_questions,
        scope="instance",
    )
    notification = [
        {
            "condition": "q_callback == True",
            "instructions": [
                {
                    "slug": "show_message",
                    "context": "self",
                    "params": {
                        "message": "A callback was requested. Confirm the time with the coordinator."
                    },
                }
            ],
        }
    ]
    loinc = "http://loinc.org"

    def compose(*codes):
        return {
            "include": [
                {
                    "system": loinc,
                    "concept": [
                        {"code": code, "display": display} for code, display in codes
                    ],
                }
            ]
        }

    valueset = base.put(
        "emr.ValueSet",
        "valueset-rounds-network",
        name="Vitals recorded on rounds",
        slug="rounds-vitals",
        description="Standard observations across the network.",
        auth_context="instance",
        status="active",
        compose=compose(("8867-4", "Heart rate"), ("8310-5", "Body temperature")),
        **audit,
    )
    base.referral_questionnaires = []
    base.referral_response_questionnaires = []
    visits = base.visit_questionnaires = {}
    doctor_notes = Questionnaire.objects.filter(
        slug="ncgdoctornotes", auth_context="instance", latest_revision__isnull=True
    ).first()
    for site, facility in enumerate(base.facilities):
        team = base.teams[site][0]
        site_audit = audit | {"facility": facility}
        visits[facility.pk] = form(
            base,
            site,
            "ambulatory-review",
            "Ambulatory review",
            "encounter",
            review,
            actions=notification,
        )
        base.referral_questionnaires.append(
            form(
                base,
                site,
                "referral-handover",
                "Referral handover",
                "referral",
                [
                    q("handover", "reason", "Reason for referral", required=True),
                    q("handover", "handover", "Information for the receiving team"),
                ],
            )
        )
        base.referral_response_questionnaires.append(
            form(
                base,
                site,
                "referral-outcome",
                "Specialist feedback",
                "referral",
                [
                    q("outcome", "review", "Specialist review", required=True),
                    q("outcome", "followup", "Follow-up arrangements"),
                ],
            )
        )
        form(
            base,
            site,
            "handover-notes",
            "Department handover checklist",
            "encounter",
            [
                q(
                    "check",
                    "handover",
                    "Items to carry into the next shift",
                    required=True,
                )
            ],
            scope="facility_organization",
            team=team,
        )
        local = base.put(
            "emr.ValueSet",
            f"valueset-rounds-{site}",
            name="Vitals recorded on rounds",
            slug=valueset.slug,
            parent=valueset,
            inherited=True,
            auth_context="facility",
            description="The facility adds blood pressure to the network's round observations.",
            status="active",
            compose=compose(
                ("8480-6", "Systolic blood pressure"),
                ("8462-4", "Diastolic blood pressure"),
            ),
            **site_audit,
        )
        base.put(
            "emr.ValueSetFacilityOrganization",
            f"valueset-team-{site}",
            valueset=local,
            organization=team,
            **audit,
        )
        local.sync_facility_org_cache()
        base.put(
            "emr.UserFacilityValueSetPreference",
            f"vitals-preference-{site}",
            user=actor,
            facility=facility,
            slug=valueset.slug,
            valueset=local,
            **audit,
        )
        base.put(
            "emr.UserValueSetPreference",
            f"vitals-favourites-{site}",
            user=actor,
            valueset=local,
            favorite_codes=[
                {"system": loinc, "code": "8867-4", "display": "Heart rate"},
                {
                    "system": loinc,
                    "code": "8480-6",
                    "display": "Systolic blood pressure",
                },
            ],
            **audit,
        )
        workspace = base.put(
            "emr.Workspace",
            f"workspace-handover-{site}",
            name="Visit and handover",
            description="Review today's measurements, care team and referral in one workspace.",
            template=encounter_workspace(),
            auth_context="facility",
            status="active",
            **site_audit,
        )
        base.put(
            "emr.WorkspaceFacilityOrganization",
            f"workspace-team-{site}",
            workspace=workspace,
            organization=team,
            **audit,
        )
        workspace.sync_facility_org_cache()
        if site == 0:
            # The walkthrough doctor opens visits here. The admin account keeps
            # the standard encounter pages.
            base.put(
                "emr.WorkSpaceUserDefault",
                "presenter-workspace",
                user=base.anchors["users"]["Doctor"],
                workspace=workspace,
                attribute="scope",
                value="all",
                **audit,
            )
        seed_resource_forms(base, site, facility, team, audit)
        encounters = [enc for enc in base.encounters if enc.facility_id == facility.pk]
        seed_handover_revisions(base, site, facility, encounters)

    load_form_responses(base, visits, choices, intake, doctor_notes, audit)


def load_form_responses(base, visits, choices, intake, doctor_notes, audit):
    actor = base.staff[0]
    for i, encounter in enumerate(base.encounters):
        if base.stays[i]:
            continue
        visit = visits[encounter.facility_id]
        contact = choices[i % len(choices)]
        callback = contact == "Phone"
        values = {
            "reason": base.cases[i].note,
            "callback": "true" if callback else "false",
            "contact": contact,
        }
        if callback:
            values["window"] = ("After 15:00", "Before noon")[i % 2]
        response = base.put(
            "emr.QuestionnaireResponse",
            f"visit-review-{i}",
            **answers(visit, values),
            patient=encounter.patient,
            encounter=encounter,
            subject_id=encounter.external_id,
            created_by=encounter.created_by or actor,
            updated_by=encounter.created_by or actor,
        )
        when = datetime.fromisoformat(encounter.period["start"]) + timedelta(minutes=7)
        base.stamp(response, when)
        if doctor_notes and i % 4 == 0:
            doctor = attending_clinician(base, encounter)
            note = base.put(
                "emr.QuestionnaireResponse",
                f"discussion-note-{i}",
                **answers(
                    doctor_notes,
                    {
                        "2": base.cases[i].note,
                        "3": "Follow-up plan discussed with the patient.",
                    },
                ),
                patient=encounter.patient,
                encounter=encounter,
                subject_id=encounter.external_id,
                created_by=doctor,
                updated_by=doctor,
            )
            base.stamp(note, when + timedelta(minutes=5))
        if encounter.status == "in_progress" and i % 8 == 0:
            # Format used by the web client's server draft restore path.
            item = visit.questions[0]
            draft = base.put(
                "emr.FormSubmission",
                f"visit-draft-{i}",
                status="draft",
                questionnaire=visit,
                patient=encounter.patient,
                encounter=encounter,
                response_dump={
                    "questionnaireResponses": {
                        "questionnaire": {
                            "id": str(visit.external_id),
                            "title": visit.title,
                            "questions": visit.questions,
                        },
                        "responses": [
                            {
                                "question_id": item["id"],
                                "link_id": item["link_id"],
                                "structured_type": None,
                                "values": [
                                    {
                                        "type": "text",
                                        "value": base.cases[i].note,
                                    }
                                ],
                            }
                        ],
                        "errors": [],
                    }
                },
                **audit,
            )
            base.stamp(draft, when + timedelta(minutes=2))
    for i, patient in enumerate(base.patients):
        response = base.put(
            "emr.QuestionnaireResponse",
            f"contact-pref-{i}",
            **answers(
                intake,
                {
                    "contact": choices[i % len(choices)],
                    "language": ("English", "Malayalam", "Hindi", "Tamil", "Kannada")[
                        i % 5
                    ],
                },
            ),
            patient=patient,
            subject_id=patient.external_id,
            **audit,
        )
        base.stamp(response, datetime.fromisoformat(base.encounters[i].period["start"]))


def seed_resource_forms(base, site, facility, team, audit):
    """Provide actual facility, location and device records for the three resource timelines."""
    model = (
        Device.objects.filter(facility=facility, deleted=False).order_by("pk").first()
    )
    if model is None:
        model = base.put(
            "emr.Device",
            f"device-handover-{site}",
            facility=facility,
            managing_organization=team,
            current_location=base.locations[site][0],
            identifier=f"MON-{site + 1:03d}",
            user_friendly_name="Mobile observations monitor",
            registered_name="Observations monitor",
            manufacturer="Horizon Medical",
            model_number="M200",
            status="active",
            availability_status="available",
            contact=[],
            **audit,
        )
    for subject, resource, title in [
        ("facility", facility, "Facility opening checklist"),
        ("location", base.locations[site][0], "Room readiness"),
        ("device", model, "Device readiness"),
    ]:
        record = form(
            base,
            site,
            f"{subject}-readiness",
            title,
            subject,
            [
                question(
                    subject,
                    "items",
                    "Checklist items completed",
                    "integer",
                    required=True,
                ),
                question(
                    subject,
                    "temperature",
                    "Room temperature (°C)",
                    "decimal",
                    code=ROOM_TEMPERATURE,
                ),
                question(subject, "note", "Shift handover note"),
            ],
        )
        for day in range(7):
            time = base.at - timedelta(days=day, minutes=30 + site * 5)
            item_count = 6 + (day + site) % 4
            temperature = round(21.8 + ((day * 7 + site * 3) % 18) / 10, 1)
            check = base.put(
                "emr.FacilityResourceQuestionnaireResponse",
                f"readiness-{site}-{subject}-{day}",
                facility=facility,
                subject_type=subject,
                subject_id=resource.external_id,
                **answers(
                    record,
                    {
                        "items": item_count,
                        "temperature": temperature,
                        "note": (
                            "Opening checks completed.",
                            "Stock replenished during morning round.",
                            "Handover reviewed with incoming shift.",
                        )[day % 3],
                    },
                ),
                **audit,
            )
            # Save a coded operational observation on the matching subject.
            obs = base.put(
                "emr.FacilityResourceObservation",
                f"readiness-obs-{site}-{subject}-{day}",
                facility=facility,
                questionnaire_response=check,
                subject_type=subject,
                subject_id=resource.external_id,
                effective_datetime=time,
                status="final",
                main_code=ROOM_TEMPERATURE,
                value_type="decimal",
                value={"value": str(temperature)},
                data_entered_by=base.staff[0],
                note="Opening checklist",
                **audit,
            )
            for row in (check, obs):
                base.stamp(row, time)


def restore_handover(questionnaire):
    active = Questionnaire.objects.filter(
        facility=questionnaire.facility,
        auth_context="facility",
        slug__iexact=questionnaire.slug,
        latest_revision=None,
    )
    if active.exists():
        return False
    try:
        with transaction.atomic():
            questionnaire.deleted = False
            questionnaire.save(update_fields=["deleted"])
    except IntegrityError:
        # A new form may have claimed the slug since the availability check.
        if active.exists():
            return False
        raise
    return True


def seed_handover_revisions(base, site, facility, encounters):
    old = [
        question(
            "shift-handover",
            "next",
            "What should the next shift review?",
            required=True,
        )
    ]
    items = deepcopy(old)
    items[0]["text"] = "What needs attention at the next handover?"
    items[0]["templates"] = [
        {
            "name": "Pending investigations",
            "content": "Review the pending laboratory reports with the receiving team.",
        },
        {
            "name": "Follow-up",
            "content": "Confirm the next follow-up appointment with the patient.",
        },
    ]
    items.append(
        question(
            "shift-handover",
            "checks",
            "Additional check",
            "group",
            repeats=True,
            questions=[
                question("shift-handover", "detail", "Check to complete", "string")
            ],
        )
    )
    revised_at = base.at - timedelta(days=6)
    handover_revision = 2
    latest = (
        Questionnaire._base_manager.select_for_update()  # noqa: SLF001 -- include archived fixture forms.
        .filter(
            external_id=stable_id(
                "emr.Questionnaire", f"form-{site}-facility-shift-handover"
            )
        )
        .first()
    )
    if latest is None:
        latest = form(
            base, site, "shift-handover", "Shift handover", "encounter", items
        )
        latest.internal_revision = handover_revision
        latest.save(update_fields=["internal_revision"])
        base.stamp(latest, revised_at)
    elif latest.deleted and not restore_handover(latest):
        return
    # A live edit moves the previous definition to a history row. Seeded answers
    # continue to use the two definitions that were available on the clinic day.
    revision_two = (
        latest
        if latest.internal_revision == handover_revision
        else Questionnaire.objects.get(
            latest_revision=latest, internal_revision=handover_revision
        )
    )
    historical = base.put(
        "emr.Questionnaire",
        f"shift-handover-revision-{site}",
        version=revision_two.version,
        title=revision_two.title,
        slug=revision_two.slug,
        subject_type=revision_two.subject_type,
        status=revision_two.status,
        facility=facility,
        auth_context=revision_two.auth_context,
        description=revision_two.description,
        latest_revision=latest,
        internal_revision=1,
        questions=old,
        questions_hash=hashlib.sha256(
            json.dumps(old, sort_keys=True).encode()
        ).hexdigest(),
    )
    base.stamp(historical, base.at - timedelta(days=100))
    for index, encounter in enumerate(encounters[:18]):
        at = datetime.fromisoformat(encounter.period["start"]) + timedelta(minutes=19)
        snapshot = historical if at < revised_at else revision_two
        values = {
            "next": (
                "Check whether the laboratory report has returned."
                if snapshot == historical
                else "Confirm the next follow-up appointment with the patient."
            )
        }
        validated = answers(snapshot, values)
        validated.update(questionnaire=latest, revision=snapshot.internal_revision)
        response = base.put(
            "emr.QuestionnaireResponse",
            f"shift-{site}-{index}",
            **validated,
            patient=encounter.patient,
            encounter=encounter,
            subject_id=encounter.external_id,
        )
        base.stamp(response, at)

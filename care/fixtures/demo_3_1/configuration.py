"""Display-ready CARE 3.1 forms, workspaces, terminology and resource history."""

import hashlib
import json
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from care.emr.resources.common import Coding
from care.emr.resources.questionnaire.spec import QuestionnaireCreateSpec
from care.emr.resources.questionnaire.utils import validate_questionnaire_response
from care.emr.resources.questionnaire_response.spec import QuestionnaireSubmitResult

# Published LOINC term for the room environmental reading on each readiness form.
# https://loinc.org/60832-3/
ROOM_TEMPERATURE = {
    "system": "http://loinc.org",
    "code": "60832-3",
    "display": "Room temperature",
}


def question(form, link, label, kind="text", **options):
    question_id = uuid5(NAMESPACE_URL, f"https://example.invalid/care31/{form}/{link}")
    return dict(id=str(question_id), link_id=link, text=label, type=kind, **options)


def form(
    ctx, site, slug, title, subject, items, scope="facility", team=None, actions=()
):
    facility = ctx.facilities[site] if site is not None else None
    fields = {
        "auth_context": scope,
        "slug": f"demo31-{slug}",
        "title": title,
        "subject_type": subject,
        "version": "1.0",
        "status": "active",
        "description": title + " for the demonstration network.",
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
    record = ctx.put(
        "emr.Questionnaire",
        f"form-{site}-{scope}-{slug}",
        **fields,
        facility=facility,
        facility_organization=team,
        created_by=ctx.staff[0],
        updated_by=ctx.staff[0],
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


def seed_configuration(ctx):
    actor = ctx.staff[0]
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
        ctx,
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

    valueset = ctx.put(
        "emr.ValueSet",
        "valueset-rounds-network",
        name="Vitals recorded on rounds",
        slug="demo31-rounds-vitals",
        description="Standard observations across the network.",
        auth_context="instance",
        status="active",
        compose=compose(("8867-4", "Heart rate"), ("8310-5", "Body temperature")),
        **audit,
    )
    ctx.referral_questionnaires = []
    ctx.referral_response_questionnaires = []
    visits = {}
    for site, facility in enumerate(ctx.facilities):
        team = ctx.teams[site][0]
        site_audit = audit | {"facility": facility}
        visits[facility.pk] = form(
            ctx,
            site,
            "ambulatory-review",
            "Ambulatory review",
            "encounter",
            review,
            actions=notification,
        )
        ctx.referral_questionnaires.append(
            form(
                ctx,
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
        ctx.referral_response_questionnaires.append(
            form(
                ctx,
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
            ctx,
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
        local = ctx.put(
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
        ctx.put(
            "emr.ValueSetFacilityOrganization",
            f"valueset-team-{site}",
            valueset=local,
            organization=team,
            **audit,
        )
        local.sync_facility_org_cache()
        ctx.put(
            "emr.UserFacilityValueSetPreference",
            f"vitals-preference-{site}",
            user=actor,
            facility=facility,
            slug=valueset.slug,
            valueset=local,
            **audit,
        )
        ctx.put(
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
        workspace = ctx.put(
            "emr.Workspace",
            f"workspace-handover-{site}",
            name="Visit and handover",
            description="Review today's measurements, care team and referral in one workspace.",
            template=encounter_workspace(),
            auth_context="facility",
            status="active",
            **site_audit,
        )
        ctx.put(
            "emr.WorkspaceFacilityOrganization",
            f"workspace-team-{site}",
            workspace=workspace,
            organization=team,
            **audit,
        )
        workspace.sync_facility_org_cache()
        if site == 0:
            ctx.put(
                "emr.WorkSpaceUserDefault",
                "presenter-workspace",
                user=actor,
                workspace=workspace,
                attribute="scope",
                value="all",
                **audit,
            )
        seed_resource_forms(ctx, site, facility, team, audit)

    for i, encounter in enumerate(ctx.encounters):
        visit = visits[encounter.facility_id]
        contact = choices[i % len(choices)]
        callback = contact != "Patient portal"
        values = {
            "reason": (
                "Review and specialist handover",
                "Follow-up after discharge",
                "Review outstanding orders",
                "Scheduled ambulatory review",
            )[i % 4],
            "callback": "true" if callback else "false",
            "contact": contact,
        }
        if callback:
            values["window"] = ("After 15:00", "Before noon")[i % 2]
        response = ctx.put(
            "emr.QuestionnaireResponse",
            f"visit-review-{i}",
            **answers(visit, values),
            patient=encounter.patient,
            encounter=encounter,
            subject_id=encounter.external_id,
            created_by=ctx.staff[0 if i == 0 else 1 + i % 18],
            updated_by=ctx.staff[0 if i == 0 else 1 + i % 18],
        )
        when = datetime.fromisoformat(encounter.period["start"]) + timedelta(minutes=7)
        ctx.stamp(response, when)
        if i % 8 == 0:
            # Format used by the web client's server draft restore path.
            item = visit.questions[0]
            draft = ctx.put(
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
                                        "value": "Awaiting the receiving team's update.",
                                    }
                                ],
                            }
                        ],
                        "errors": [],
                    }
                },
                **audit,
            )
            ctx.stamp(draft, when + timedelta(minutes=2))
    for i, patient in enumerate(ctx.patients):
        ctx.put(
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


def seed_resource_forms(ctx, site, facility, team, audit):
    """Provide actual facility, location and device records for the three resource timelines."""
    model = ctx.put(
        "emr.Device",
        f"device-handover-{site}",
        facility=facility,
        managing_organization=team,
        current_location=ctx.locations[site][0],
        identifier=f"SIM-MON-{site + 1:03d}",
        user_friendly_name="Mobile observations monitor",
        registered_name="Observations monitor",
        manufacturer="Demo Instruments",
        model_number="SIM-31",
        status="active",
        availability_status="available",
        contact=[],
        **audit,
    )
    for subject, resource, title in [
        ("facility", facility, "Facility opening checklist"),
        ("location", ctx.locations[site][0], "Room readiness"),
        ("device", model, "Monitor readiness"),
    ]:
        record = form(
            ctx,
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
            time = ctx.at - timedelta(days=day, minutes=30 + site * 5)
            item_count = 6 + (day + site) % 4
            temperature = round(21.8 + ((day * 7 + site * 3) % 18) / 10, 1)
            check = ctx.put(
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
            obs = ctx.put(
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
                data_entered_by=ctx.staff[0],
                note="Opening checklist",
                **audit,
            )
            for row in (check, obs):
                ctx.stamp(row, time)


def seed_specimens(ctx):
    """Give the lab queue paired open tubes and a separate history of collected tubes."""
    codes = "http://snomed.info/sct"
    specimen_system = "http://terminology.hl7.org/CodeSystem/v2-0487"
    cap_system = "http://terminology.hl7.org/CodeSystem/container-cap"
    definitions = [
        (
            "cbc",
            "Complete blood count",
            "26604007",
            "BLD",
            "Whole blood",
            "lavender",
            3,
        ),
        ("glucose", "Blood glucose", "33747003", "PLAS", "Plasma", "grey", 2),
    ]
    for site, facility in enumerate(ctx.facilities):
        fslug = f"f-{facility.external_id}-demo31-"
        location = ctx.locations[site][2]
        lab = ctx.put(
            "emr.HealthcareService",
            f"phlebotomy-{site}",
            name="Specimen collection",
            internal_type="lab",
            facility=facility,
            locations=[location.pk],
            managing_organization=ctx.teams[site][2],
            styling_metadata={},
            service_type={},
            extra_details="Morning collection and afternoon review.",
        )
        root = ctx.put(
            "emr.ResourceCategory",
            f"lab-menu-{site}",
            title="Laboratory",
            slug=fslug + "lab",
            resource_type="activity_definition",
            resource_sub_type="laboratory",
            facility=facility,
        )
        group = ctx.put(
            "emr.ResourceCategory",
            f"lab-blood-{site}",
            title="Blood studies",
            slug=fslug + "blood",
            resource_type="activity_definition",
            resource_sub_type="laboratory",
            facility=facility,
            parent=root,
            is_child=True,
        )
        # Include the protagonist and multiple further patients across several shifts.
        candidates = [enc for enc in ctx.encounters if enc.facility_id == facility.pk][
            :18
        ]
        for slug, title, code, type_code, specimen_label, cap, amount in definitions:
            specimen_type = {
                "system": specimen_system,
                "code": type_code,
                "display": specimen_label,
            }
            quantity = {
                "value": amount,
                "unit": {
                    "system": "http://unitsofmeasure.org",
                    "code": "mL",
                    "display": "mL",
                },
            }
            tube = ctx.put(
                "emr.SpecimenDefinition",
                f"tube-{site}-{slug}",
                facility=facility,
                slug=fslug + slug + "-tube",
                title=specimen_label + " collection tube",
                description="Standard collection for " + title.lower() + ".",
                status="active",
                type_collected=specimen_type,
                collection={"quantity": quantity},
                type_tested={
                    "is_derived": False,
                    "preference": "preferred",
                    "container": {
                        "description": cap.title() + "-top tube",
                        "cap": {
                            "system": cap_system,
                            "code": cap,
                            "display": cap.title(),
                        },
                    },
                },
            )
            activity = ctx.put(
                "emr.ActivityDefinition",
                f"lab-activity-{site}-{slug}",
                facility=facility,
                slug=fslug + slug,
                title=title,
                classification="laboratory",
                status="active",
                kind="service_request",
                category=group,
                locations=[location.pk],
                code={"system": codes, "code": code, "display": title},
                healthcare_service=lab,
                description=title + " with a specimen requirement.",
                diagnostic_report_codes=[],
                specimen_requirements=[tube.pk],
            )
            for j, encounter in enumerate(candidates):
                # Keep the first five active orders open for the collection queue.
                finished = encounter.status == "completed" or (j >= 5 and j % 3 == 0)  # noqa: PLR2004
                at = datetime.fromisoformat(encounter.period["start"]) + timedelta(
                    minutes=3
                )
                request = ctx.put(
                    "emr.ServiceRequest",
                    f"tube-order-{site}-{slug}-{j}",
                    facility=facility,
                    patient=encounter.patient,
                    encounter=encounter,
                    title=title,
                    category="laboratory",
                    intent="order",
                    priority="urgent" if j % 7 == 1 else "routine",
                    status="completed" if finished else "active",
                    occurance=at,
                    code=activity.code,
                    locations=[location.pk],
                    healthcare_service=lab,
                    activity_definition=activity,
                    requester=ctx.staff[0],
                )
                ctx.stamp(request, at)
                sample = ctx.put(
                    "emr.Specimen",
                    f"tube-sample-{site}-{slug}-{j}",
                    facility=facility,
                    patient=encounter.patient,
                    encounter=encounter,
                    service_request=request,
                    specimen_definition=tube,
                    specimen_type=specimen_type,
                    status="available" if finished else "draft",
                    accession_identifier=f"CG-{site + 1}-{slug.upper()}-{j + 1:03d}",
                    received_time=at + timedelta(minutes=12) if finished else None,
                    collection={
                        "quantity": quantity,
                        "collector": str(ctx.staff[0].external_id),
                        "collected_date_time": (at + timedelta(minutes=8)).isoformat(),
                    }
                    if finished
                    else {},
                )
                ctx.stamp(sample, at + timedelta(minutes=12 if finished else 1))

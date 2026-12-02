"""Printable case summaries, time-limited tags and a versioned form for the stage."""

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timedelta

from care.emr.models.account import Account
from care.emr.models.encounter import Encounter
from care.emr.models.questionnaire import Questionnaire
from care.emr.models.report.template import Template
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.tag_config import TagDeleteRequest
from care.emr.reports.context_builder.data_point_registry import DataPointRegistry
from care.emr.reports.renderer.generators import GeneratorRegistry
from care.emr.reports.renderer.renderer import Renderer
from care.emr.resources.facility.spec import PrintTemplate
from care.emr.resources.report.template.spec import TemplateCreateSpec
from care.emr.tagging.base import SingleFacilityTagManager
from care.fixtures.demo_3_1.configuration import answers, form, question
from care.security.models import RoleModel
from care.security.roles.role import STAFF_ROLE

VISIT_SUMMARY = """
<h1>Visit handover</h1>
<p>{{ encounter.facility.name }} · {{ encounter.start_time | date }}</p>
<h2>{{ encounter.patient.name }}</h2>
<p>{{ encounter.encounter_class }} · {{ encounter.status }}</p>
<h3>Clinical findings</h3>
<table><thead><tr><th>Finding</th><th>Severity</th><th>Status</th></tr></thead>
<tbody>{% for diagnosis in encounter.diagnoses %}
<tr><td>{{ diagnosis.name }}</td><td>{{ diagnosis.severity }}</td><td>{{ diagnosis.clinical_status }}</td></tr>
{% endfor %}</tbody></table>
<h3>Requested services</h3>
<table><thead><tr><th>Order</th><th>Status</th><th>Priority</th></tr></thead>
<tbody>{% for item in encounter.service_requests %}
<tr><td>{{ item.title }}</td><td>{{ item.status }}</td><td>{{ item.priority }}</td></tr>
{% endfor %}</tbody></table>
<p>Prepared by {{ encounter.created_by.full_name }} · {{ encounter.created_date | datetime }}</p>
"""
ACCOUNT_SUMMARY = """
<h1>Account statement</h1><p>{{ account.facility.name }}</p>
<h2>{{ account.patient.name }}</h2><p>{{ account.name }}</p>
<table><tr><th>Invoiced</th><th>Paid</th><th>Balance</th></tr><tr>
<td>{{ account.total_gross | currency }}</td><td>{{ account.total_paid | currency }}</td>
<td>{{ account.total_balance | currency }}</td></tr></table>
<p>Statement calculated {{ account.calculated_at | datetime }}</p>
"""
PATIENT_SUMMARY = """
<h1>Patient summary</h1><h2>{{ patient.name }}</h2>
<table><tr><th>Date of birth</th><th>Blood group</th></tr>
<tr><td>{{ patient.date_of_birth | date }}</td><td>{{ patient.blood_group }}</td></tr></table>
"""
REPORT_STYLE = """<style>
body { font: 12pt sans-serif; color: #132b34; margin: 10mm }
h1 { font-size: 30pt; color: #0d5366 } h2 { margin-top: 12mm }
h3 { font-size: 13pt; margin-top: 8mm } table { width: 100%; border-collapse: collapse }
th, td { border-bottom: 1px solid #cbd7db; padding: 6pt; text-align: left }
</style>"""


def seed_documents(ctx, site, facility):
    shapes = [
        ("default", "A4", "portrait"),
        ("invoice", "A4", "portrait"),
        ("payment_receipt", "A5", "landscape"),
    ]
    configs = []
    for slug, size, orientation in shapes:
        config = PrintTemplate(
            slug=slug,
            page={
                "size": size,
                "orientation": orientation,
                "margin": {"top": 16, "bottom": 15, "left": 14, "right": 14},
            },
            watermark={
                "enabled": True,
                "opacity": 0.06,
                "rotation": -28,
                "text": "SIMULATION",
            },
            print_setup={"auto_print": False},
        )
        configs.append(config.model_dump(mode="json", exclude_none=True))
    facility.print_templates = configs
    facility.save(update_fields=["print_templates"])
    for slug, title, context, kind, content in [
        (
            "visit-handover",
            "Visit handover",
            "encounter_base",
            "encounter_report",
            VISIT_SUMMARY,
        ),
        (
            "account-statement",
            "Account statement",
            "account_base",
            "account_report",
            ACCOUNT_SUMMARY,
        ),
        (
            "patient-summary",
            "Patient summary",
            "patient_base",
            "patient_summary",
            PATIENT_SUMMARY,
        ),
    ]:
        template = {
            "name": title,
            "description": f"{facility.name} · synthetic demonstration",
            "template_data": REPORT_STYLE
            + content
            + "<footer>Synthetic demonstration record</footer>",
            "template_type": kind,
            "context": context,
            "default_format": "pdf",
            "status": "active",
        }
        TemplateCreateSpec(**template, slug_value=slug, facility=facility.external_id)
        ctx.put(
            "emr.Template",
            f"print-{site}-{slug}",
            **template,
            facility=facility,
            slug=Template.calculate_slug_from_facility(facility.external_id, slug),
        )


def apply_timed_tag(ctx, resource, tag, expires):
    # Use the normal resource fields and deletion schedule, anchored to the event
    # date. A rerun preserves tags applied independently by a presenter.
    manager = SingleFacilityTagManager()
    ids = list(manager.get_resource_tag(resource))
    if tag.pk not in ids:
        ids.append(tag.pk)
    manager.set_instance_tag(resource, ids)
    manager.set_expiry_data(resource, tag, str(expires))
    resource.save(update_fields=["tags", "tags_data"])
    TagDeleteRequest.create_delete_request(tag.resource, resource.pk, tag, expires)
    ctx.writes["emr.TagDeleteRequest"] += 1


def seed_tags(ctx, site, facility, encounters):
    bookings = TokenBooking.objects.filter(
        token_slot__resource__facility=facility,
        token_slot__start_datetime__date=ctx.at.date(),
    ).order_by("token_slot__start_datetime", "external_id")[:8]
    for kind, label, instances in [
        ("encounter", "Handover this shift", encounters[:8]),
        ("token_booking", "Confirm follow-up", bookings),
    ]:
        tag = ctx.put(
            "emr.TagConfig",
            f"tag-expiry-{site}-{kind}",
            facility=facility,
            display=label,
            category="admin",
            status="active",
            resource=kind,
            description="Temporary coordination reminder for the current shift.",
            expiry_metadata={
                "autoset_expiry": True,
                "expiry_offset": {"hours": 24},
                "modification_allowed": True,
            },
        )
        for index, obj in enumerate(instances):
            apply_timed_tag(ctx, obj, tag, ctx.at + timedelta(hours=24 + index))


def seed_handover_revisions(ctx, site, facility, encounters):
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
    latest = form(ctx, site, "shift-handover", "Shift handover", "encounter", items)
    Questionnaire.objects.filter(pk=latest.pk).update(internal_revision=2)
    latest.internal_revision = 2
    historical = ctx.put(
        "emr.Questionnaire",
        f"shift-handover-revision-{site}",
        version=latest.version,
        title=latest.title,
        slug=latest.slug,
        subject_type=latest.subject_type,
        status=latest.status,
        facility=facility,
        auth_context=latest.auth_context,
        description=latest.description,
        latest_revision=latest,
        internal_revision=1,
        questions=old,
        questions_hash=hashlib.sha256(
            json.dumps(old, sort_keys=True).encode()
        ).hexdigest(),
    )
    revised_at = ctx.at - timedelta(days=6)
    ctx.stamp(historical, ctx.at - timedelta(days=100))
    ctx.stamp(latest, revised_at)
    for index, encounter in enumerate(encounters[:18]):
        at = datetime.fromisoformat(encounter.period["start"]) + timedelta(minutes=19)
        snapshot = historical if at < revised_at else latest
        values = {
            "next": (
                "Check whether the laboratory report has returned."
                if snapshot == historical
                else "Confirm the next follow-up appointment with the patient."
            )
        }
        validated = answers(snapshot, values)
        validated.update(questionnaire=latest, revision=snapshot.internal_revision)
        response = ctx.put(
            "emr.QuestionnaireResponse",
            f"shift-{site}-{index}",
            **validated,
            patient=encounter.patient,
            encounter=encounter,
            subject_id=encounter.external_id,
        )
        ctx.stamp(response, at)


def seed_diagnostic_history(ctx):
    for i, encounter in enumerate(ctx.encounters):
        actor = ctx.staff[1 + (i % 3) * 6]
        at = datetime.fromisoformat(encounter.period["start"])
        if i % 6 in (0, 1, 4, 5):
            observed = ctx.conditions[i]
            symptom = ctx.put(
                "emr.Condition",
                f"visit-symptom-{i}",
                patient=encounter.patient,
                encounter=encounter,
                category="problem_list_item",
                code=observed.code,
                body_site=observed.body_site,
                severity=observed.severity,
                clinical_status=observed.clinical_status,
                verification_status="confirmed",
                recorded_date=at + timedelta(minutes=3),
                onset=observed.onset,
                note="Patient-reported concern at intake.",
                created_by=actor,
                updated_by=actor,
            )
            ctx.stamp(symptom, at + timedelta(minutes=3))
        if i % 4 == 0:
            previous = Encounter.objects.get(
                external_identifier=f"PRE-{i + 1:04d}", patient=encounter.patient
            )
            previous_at = datetime.fromisoformat(previous.period["start"]) + timedelta(
                minutes=12
            )
            older_order = ctx.put(
                "emr.ServiceRequest",
                f"followup-prior-order-{i}",
                patient=encounter.patient,
                encounter=previous,
                facility=previous.facility,
                title="Prior glucose measurement",
                category="laboratory",
                status="completed",
                intent="order",
                priority="routine",
                requester=actor,
                code={
                    "system": "http://loinc.org",
                    "code": "2339-0",
                    "display": "Glucose [Mass/volume] in Blood",
                },
                occurance=previous_at,
                locations=[ctx.locations[i % 3][2].pk],
                note="Baseline investigation from the previous visit.",
            )
            ctx.stamp(older_order, previous_at)
        final = ctx.reports[i]
        if final and i % 6 == 0:
            preliminary = ctx.put(
                "emr.DiagnosticReport",
                f"preliminary-{i}",
                patient=encounter.patient,
                encounter=encounter,
                facility=encounter.facility,
                service_request=ctx.service_requests[i],
                status="preliminary",
                category=final.category,
                code=final.code,
                conclusion="Specimen received. Final review is pending.",
                created_by=actor,
                updated_by=actor,
            )
            ctx.stamp(preliminary, at + timedelta(minutes=45))


def seed_extras(ctx):
    seed_diagnostic_history(ctx)
    role = RoleModel.objects.get(name=STAFF_ROLE.name)
    for site, facility in enumerate(ctx.facilities):
        encounters = [enc for enc in ctx.encounters if enc.facility_id == facility.pk]
        ctx.put(
            "emr.FacilityOrganizationUser",
            f"service-directory-{site}",
            organization=ctx.teams[site][2],
            user=ctx.staff[-1],
            role=role,
        )
        seed_tags(ctx, site, facility, encounters)
        seed_documents(ctx, site, facility)
        seed_handover_revisions(ctx, site, facility, encounters)
    ctx.put(
        "emr.Action",
        "appointment-check-in-reminder",
        name="Confirm contact preference",
        description="Remind reception to verify the patient's preferred follow-up channel.",
        action_context="APPOINTMENT",
        performable=True,
        facility=None,
        actions=[
            {
                "condition": "True",
                "instructions": [
                    {
                        "slug": "show_message",
                        "context": "self",
                        "params": {
                            "message": "Confirm the preferred follow-up channel at check-in."
                        },
                    }
                ],
            }
        ],
    )


def seed_report_archive(ctx):
    """Write openable reports after seed_attachments has checked the local store."""
    generator = GeneratorRegistry.get("pdf")()
    renderer = Renderer(generator)
    for i, encounter in enumerate(ctx.encounters[:18]):
        patient = encounter.patient
        account = Account.objects.get(primary_encounter=encounter)
        created = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=53
        )
        for slug, target in [
            ("visit-handover", encounter),
            ("account-statement", account),
            ("patient-summary", patient),
        ]:
            template = Template.objects.get(
                facility=encounter.facility,
                slug=Template.calculate_slug_from_facility(
                    encounter.facility.external_id, slug
                ),
            )
            context_type = DataPointRegistry.get(template.context)
            context = {context_type.context_key: context_type(context=target)}
            options = generator.options_model.model_validate(template.options)
            binary = renderer.render(template.template_data, context, options)
            # Keep a superseded document alongside the current copy for each
            # facility's protagonist so archive filtering always has a real file.
            for archived in [False, True] if i < len(ctx.facilities) else [False]:
                at = created - timedelta(minutes=5) if archived else created
                update = {
                    "name": f"{template.name} CG-{i + 1:05d}"
                    + (" (earlier copy)" if archived else ""),
                    "associating_id": str(target.external_id),
                    "template": template,
                    "report_type": template.template_type,
                    "upload_completed": False,
                    "is_archived": archived,
                    "archived_by": ctx.staff[0] if archived else None,
                    "archive_reason": "Replaced at handover." if archived else "",
                    "archived_datetime": created if archived else None,
                    "meta": {
                        "output_format": "pdf",
                        "mime_type": "application/pdf",
                        "template_id": str(template.external_id),
                        "generated_at": at.isoformat(),
                    },
                }
                report = ctx.put(
                    "emr.ReportUpload", f"stored-{slug}-{i}-{archived}", **update
                )
                report.internal_name = f"{report.external_id}.pdf"
                report.files_manager.put_object(
                    report, binary, ContentType="application/pdf"
                )
                report.upload_completed = True
                report.save(
                    update_fields=["internal_name", "upload_completed"],
                    skip_internal_name=True,
                )
                ctx.stamp(report, at)

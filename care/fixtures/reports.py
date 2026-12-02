"""Report templates, uploaded referral summaries and generated patient documents."""

from datetime import datetime, timedelta
from html import escape
from urllib.parse import urlsplit

from django.core.management import CommandError
from weasyprint import HTML

from care.emr.models.account import Account
from care.emr.models.report.template import Template
from care.emr.reports.context_builder.data_point_registry import DataPointRegistry
from care.emr.reports.renderer.generators import GeneratorRegistry
from care.emr.reports.renderer.renderer import Renderer
from care.emr.resources.facility.spec import PrintTemplate
from care.emr.resources.report.template.spec import TemplateCreateSpec
from care.utils.csp.config import BucketType, get_client_config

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


def load_report_templates(base, site, facility):
    shapes = [
        ("default", "A4", "portrait"),
        ("invoice", "A4", "portrait"),
        ("payment_receipt", "A5", "landscape"),
    ]
    configs = {item["slug"]: item for item in facility.print_templates or []}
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
        configs.setdefault(slug, config.model_dump(mode="json", exclude_none=True))
    facility.print_templates = list(configs.values())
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
        base.put(
            "emr.Template",
            f"print-{site}-{slug}",
            **template,
            facility=facility,
            slug=Template.calculate_slug_from_facility(facility.external_id, slug),
        )


def load_documents(base):
    """Write synthetic PDFs to configured patient and report storage."""
    # Check both effective write endpoints; role-based AWS has no explicit endpoint.
    local_hosts = {
        "localhost",
        "127.0.0.1",
        "::1",
        "localstack",
        "minio",
        "care31-seed-minio",
    }
    for bucket_type in (BucketType.PATIENT, BucketType.REPORT):
        config, bucket = get_client_config(bucket_type)
        endpoint = urlsplit(config.get("endpoint_url") or "")
        if (
            not bucket
            or endpoint.scheme not in {"http", "https"}
            or endpoint.hostname not in local_hosts
        ):
            raise CommandError(
                "CARE_DEMO_FILES requires local MinIO or LocalStack patient and report storage."
            )
    for i, patient in enumerate(base.patients[:30]):
        encounter = base.encounters[i]
        referral = base.referrals.get(i)
        if not referral:
            continue
        facility = encounter.facility
        created = datetime.fromisoformat(encounter.period["start"]) + timedelta(hours=2)
        archived = i % 5 == 3  # noqa: PLR2004 -- every fourth case in five has a superseded PDF.
        title = "Referral summary"
        clinical_note = base.conditions[i].note
        doc = f"""<style>@page {{size:A5;margin:19mm}}body{{font:12pt sans-serif;color:#142635}}
        h1{{font-size:26pt;margin-bottom:6pt}}small{{color:#476270}}hr{{margin:18pt 0}}</style>
        <small>{escape(facility.name)}</small><h1>{title}</h1><p>{escape(patient.name)}</p>
        <hr><b>Requested service</b><p>{escape(referral.title)}</p><b>Clinical summary</b>
        <p>{escape(clinical_note)}</p><b>Receiving service</b><p>{escape(referral.availability.name)}</p>
        <hr><small>{created:%d %B %Y} · Fictional training record</small>"""
        pdf = HTML(string=doc).write_pdf()
        file = base.put(
            "emr.FileUpload",
            f"referral-pdf-{i}",
            file_type="referral",
            file_category="unspecified",
            associating_id=str(referral.external_id),
            name=f"Referral summary {str(referral.external_id)[:8]}",
            upload_completed=True,
            is_archived=archived,
            archived_by=base.staff[0] if archived else None,
            archive_reason="Superseded by the receiving service's review."
            if archived
            else "",
            archived_datetime=created + timedelta(hours=2) if archived else None,
            meta={"mime_type": "application/pdf", "size": len(pdf)},
        )
        # Stable keys also make S3 writes replayable if the SQL transaction is rolled back.
        file.internal_name = f"{file.external_id}.pdf"
        file.save(update_fields=["internal_name"], skip_internal_name=True)
        file.files_manager.put_object(file, pdf, ContentType="application/pdf")
        base.stamp(file, created)
        base.put(
            "emr.ReferralResource",
            f"referral-file-{i}",
            referral=referral,
            resource_type="file_upload",
            resource_id=file.external_id,
            attachment_type="source",
        )
    seed_report_archive(base)


def seed_report_archive(base):
    """Generate the archived and active files with the application report renderer."""
    generator = GeneratorRegistry.get("pdf")()
    renderer = Renderer(generator)
    for i, encounter in enumerate(base.encounters[:18]):
        patient = encounter.patient
        account = (
            Account.objects.filter(primary_encounter=encounter, patient=patient)
            .order_by("pk")
            .first()
        )
        created = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=53
        )
        documents = [
            ("visit-handover", encounter),
            ("patient-summary", patient),
        ]
        if account:
            documents.append(("account-statement", account))
        # The original default catalogue includes a Treatment Summary at the primary facility.
        if (
            encounter.status == "completed"
            and Template.objects.filter(
                facility=encounter.facility,
                slug=Template.calculate_slug_from_facility(
                    encounter.facility.external_id, "treatment-summary"
                ),
            ).exists()
        ):
            documents.append(("treatment-summary", encounter))
        for slug, target in documents:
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
            # Keep a superseded document alongside the current copy for the first
            # patient at each facility so archive filtering always has a real file.
            for archived in [False, True] if i < len(base.facilities) else [False]:
                at = created - timedelta(minutes=5) if archived else created
                update = {
                    "name": f"{template.name} · {patient.name}"
                    + (" (earlier copy)" if archived else ""),
                    "associating_id": str(target.external_id),
                    "template": template,
                    "report_type": template.template_type,
                    "upload_completed": False,
                    "is_archived": archived,
                    "archived_by": base.staff[0] if archived else None,
                    "archive_reason": "Replaced at handover." if archived else "",
                    "archived_datetime": created if archived else None,
                    "meta": {
                        "output_format": "pdf",
                        "mime_type": "application/pdf",
                        "template_id": str(template.external_id),
                        "generated_at": at.isoformat(),
                    },
                }
                report = base.put(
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
                base.stamp(report, at)

"""Populate the demo's own object store with synthetic, openable referral PDFs."""

from datetime import datetime, timedelta
from html import escape
from urllib.parse import urlsplit

from django.core.management import CommandError
from weasyprint import HTML

from care.fixtures.demo_3_1.extras import seed_report_archive
from care.utils.csp.config import BucketType, get_client_config


def seed_attachments(ctx):
    # Check the effective write configuration, which can disregard settings under role-based AWS.
    local_hosts = {"minio", "care31-seed-minio", "localhost", "127.0.0.1", "::1"}
    for bucket_type in (BucketType.PATIENT, BucketType.REPORT):
        config, bucket = get_client_config(bucket_type)
        endpoint = urlsplit(config.get("endpoint_url") or "")
        if (
            not bucket
            or endpoint.scheme not in {"http", "https"}
            or endpoint.hostname not in local_hosts
        ):
            raise CommandError(
                "Configure the local MinIO patient and report storage before seeding attachments."
            )
    for i, patient in enumerate(ctx.patients[:30]):
        encounter = ctx.encounters[i]
        referral = ctx.referrals.get(i)
        if not referral:
            continue
        facility = encounter.facility
        created = datetime.fromisoformat(encounter.period["start"]) + timedelta(hours=2)
        archived = i % 5 == 3  # noqa: PLR2004 -- every fourth case in five has a superseded PDF.
        title = "Referral summary"
        clinical_note = ctx.conditions[i].note
        doc = f"""<style>@page {{size:A5;margin:19mm}}body{{font:12pt sans-serif;color:#142635}}
        h1{{font-size:26pt;margin-bottom:6pt}}small{{color:#476270}}hr{{margin:18pt 0}}</style>
        <small>{escape(facility.name)}</small><h1>{title}</h1><p>{escape(patient.name)} · CG-{i + 1:05}</p>
        <hr><b>Requested service</b><p>{escape(referral.title)}</p><b>Clinical summary</b>
        <p>{escape(clinical_note)}</p><b>Receiving service</b><p>{escape(referral.availability.name)}</p>
        <hr><small>{created:%d %B %Y} · Fictional training record</small>"""
        pdf = HTML(string=doc).write_pdf()
        file = ctx.put(
            "emr.FileUpload",
            f"referral-pdf-{i}",
            file_type="referral",
            file_category="unspecified",
            associating_id=str(referral.external_id),
            name=f"Referral summary CG-{i + 1:05}.pdf",
            upload_completed=True,
            is_archived=archived,
            archived_by=ctx.staff[0] if archived else None,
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
        ctx.stamp(file, created)
        ctx.put(
            "emr.ReferralResource",
            f"referral-file-{i}",
            referral=referral,
            resource_type="file_upload",
            resource_id=file.external_id,
            attachment_type="source",
        )
    seed_report_archive(ctx)

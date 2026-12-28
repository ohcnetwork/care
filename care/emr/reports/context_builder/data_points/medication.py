from datetime import datetime
from decimal import Decimal

from django.utils import timezone
from django_filters import rest_framework as filters

from care.emr.models.medication_request import (
    MedicationRequest,
    MedicationRequestPrescription,
)
from care.emr.reports.context_builder.data_points.base import (
    Field,
    QuerysetContextBuilder,
)
from care.emr.reports.context_builder.data_points.user import (
    SingleUserRelatedContextBuilder,
)
from care.emr.reports.context_builder.tag import QuerysetTagContextBuilder
from care.emr.reports.context_builder.utils import format_date
from care.utils.filters.multiselect import MultiSelectFilter

STATUS_DISPLAY = {
    "active": "Active",
    "on_hold": "On Hold",
    "cancelled": "Cancelled",
    "completed": "Completed",
    "entered_in_error": "Entered in Error",
    "stopped": "Stopped",
    "draft": "Draft",
    "unknown": "Unknown",
}

INTENT_DISPLAY = {
    "proposal": "Proposal",
    "plan": "Plan",
    "order": "Order",
    "original_order": "Original Order",
    "reflex_order": "Reflex Order",
    "filler_order": "Filler Order",
    "instance_order": "Instance Order",
    "option": "Option",
}

PRIORITY_DISPLAY = {
    "routine": "Routine",
    "urgent": "Urgent",
    "asap": "ASAP",
    "stat": "STAT",
}


class MedicationRequestReportFilter(filters.FilterSet):
    intent = filters.CharFilter(lookup_expr="iexact")
    priority = filters.CharFilter(lookup_expr="iexact")
    status = MultiSelectFilter(field_name="status")
    exclude_status = MultiSelectFilter(field_name="status", exclude=True)


class MedicationPrescriptionReportFilter(filters.FilterSet):
    status = filters.CharFilter(lookup_expr="iexact")


def format_quantity_value(value):
    value = Decimal(value)
    return str(int(value)) if value % 1 == 0 else str(value)


def format_local_date(value):
    if not value:
        return ""
    value = datetime.fromisoformat(value)
    if timezone.is_naive(value):
        return format_date(value)
    return format_date(timezone.localtime(value))


def format_timing_range(bounds_range):
    low, high = bounds_range["low"], bounds_range["high"]
    low_value, high_value = (
        format_quantity_value(low["value"]),
        format_quantity_value(high["value"]),
    )
    if low["unit"] == high["unit"]:
        return f"{low_value}-{high_value} {high['unit']}"
    return f"{low_value} {low['unit']} - {high_value} {high['unit']}"


def format_timing_period(period):
    start = format_local_date(period.get("start"))
    end = format_local_date(period.get("end"))
    if start and end:
        return f"{start} to {end}"
    if start:
        return f"From {start}"
    if end:
        return f"Until {end}"
    return ""


def format_timing_bounds(repeat):
    if duration := repeat.get("bounds_duration"):
        return f"{format_quantity_value(duration['value'])} {duration['unit']}"
    if bounds_range := repeat.get("bounds_range"):
        return format_timing_range(bounds_range)
    if period := repeat.get("bounds_period"):
        return format_timing_period(period)
    return ""


class DosageInstructionContextBuilder(QuerysetContextBuilder):
    def get_context(self):
        return self.parent_context.dosage_instruction

    dosage = Field(
        display="Dosage",
        mapping=lambda d: (
            f"{int(Decimal(d.get('dose_and_rate', {}).get('dose_quantity', {}).get('value', 0))) if Decimal(d.get('dose_and_rate', {}).get('dose_quantity', {}).get('value', 0)) % 1 == 0 else d.get('dose_and_rate', {}).get('dose_quantity', {}).get('value', '')} "
            f"{d.get('dose_and_rate', {}).get('dose_quantity', {}).get('unit', {}).get('display', '')}"
            if d.get("dose_and_rate")
            and d.get("dose_and_rate", {}).get("dose_quantity")
            else ""
        ).strip(),
        preview_value="2 tablet",
        description="Dose quantity for the medication",
    )

    frequency = Field(
        display="Frequency",
        mapping=lambda d: (
            d.get("timing", {}).get("code", {}).get("display", "")
            if d.get("timing")
            and d.get("timing").get("code")
            and d.get("timing", {}).get("code", {}).get("display")
            else "As Per Needed"
        ),
        preview_value="3 times every 1 day",
        description="Frequency of the medication dosage",
    )

    duration = Field(
        display="Duration",
        mapping=lambda d: format_timing_bounds(d.get("timing", {}).get("repeat", {})),
        preview_value="2 d",
        description="Duration for which the medication is to be taken: a duration, a range or a start and end date",
    )

    site = Field(
        display="Site",
        mapping=lambda d: d.get("site", {}).get("display", "") if d.get("site") else "",
        preview_value="Structure of product of conception of ectopic pregnancy",
        description="Site of administration for the medication",
    )

    method = Field(
        display="Method",
        mapping=lambda d: (
            d.get("method", {}).get("display", "") if d.get("method") else ""
        ),
        preview_value="Injection",
        description="Method of administration for the medication",
    )
    route = Field(
        display="Route",
        mapping=lambda d: (
            d.get("route", {}).get("display", "") if d.get("route") else ""
        ),
        preview_value="Peritumoural route",
        description="Route of administration for the medication",
    )


class MedicationRequestContextBuilder(QuerysetContextBuilder):
    filterset_class = MedicationRequestReportFilter
    __filterset_backends__ = [filters.DjangoFilterBackend]

    name = Field(
        display="Medication",
        preview_value="Morphine sulfate 60 mg oral tablet",
        mapping=lambda m: (
            m.medication.get("display", "")
            if m.medication
            else (m.requested_product.name if m.requested_product else "")
        ),
        description="Name of the medication",
    )
    status = Field(
        display="Status",
        preview_value="Active",
        mapping=lambda m: (
            STATUS_DISPLAY.get(m.status, m.status.title()) if m.status else ""
        ),
        description="Status of the medication",
    )
    intent = Field(
        display="Intent",
        preview_value="Order",
        mapping=lambda m: (
            INTENT_DISPLAY.get(m.intent, m.intent.title()) if m.intent else ""
        ),
        description="Intent of the medication",
    )
    priority = Field(
        display="Priority",
        preview_value="Routine",
        mapping=lambda m: (
            PRIORITY_DISPLAY.get(m.priority, m.priority.title()) if m.priority else ""
        ),
        description="Priority of the medication",
    )
    authored_on = Field(
        display="Authored On",
        preview_value="2025-11-30T18:30:00Z",
        description="Date when the medication was authored",
    )
    dosage_instructions = Field(
        display="Dosage Instructions",
        preview_value="",
        description="Dosage instructions for the medication",
        target_context=DosageInstructionContextBuilder,
    )
    note = Field(
        display="Note",
        preview_value="",
        description="Additional notes about the medication",
    )

    def get_context(self):
        return MedicationRequest.objects.filter(prescription=self.parent_context)


MEDICATION_PRESCRIPTION_STATUS_DISPLAY = {
    "active": "Active",
    "on_hold": "On Hold",
    "ended": "Ended",
    "stopped": "Stopped",
    "completed": "Completed",
    "cancelled": "Cancelled",
    "entered_in_error": "Entered in Error",
    "draft": "Draft",
}


class MedicationPrescriptionContextBuilder(QuerysetContextBuilder):
    filterset_class = MedicationPrescriptionReportFilter
    __filterset_backends__ = [filters.DjangoFilterBackend]

    name = Field(
        display="Name",
        preview_value="",
        description="Name of the medication prescription",
    )
    medications = Field(
        display="Medication",
        preview_value="",
        target_context=MedicationRequestContextBuilder,
        description="Details of the medication prescription",
    )
    status = Field(
        display="Status",
        preview_value="Active",
        description="Status of the medication prescription",
        mapping=lambda m: (
            MEDICATION_PRESCRIPTION_STATUS_DISPLAY.get(m.status, m.status.title())
            if m.status
            else ""
        ),
    )
    prescribed_by = Field(
        display="Prescribed By",
        preview_value="",
        target_context=SingleUserRelatedContextBuilder,
        description="Details of the prescriber",
    )
    tags = Field(
        display="Prescription Tags",
        target_context=QuerysetTagContextBuilder,
        preview_value="",
        description="Tags associated with the prescription",
    )
    note = Field(
        display="Note",
        preview_value="",
        description="Additional notes about the prescription",
    )

    def get_context(self):
        return MedicationRequestPrescription.objects.filter(
            encounter=self.parent_context
        )

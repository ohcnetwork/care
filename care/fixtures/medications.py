"""Medication reconciliation, prescribing and pharmacy records for the clinic visits."""

from datetime import datetime, timedelta
from typing import NamedTuple

from dateutil.relativedelta import relativedelta
from django.apps import apps
from django.utils import timezone

from care.emr.models.inventory_item import InventoryItem
from care.emr.models.medication_dispense import MedicationDispense
from care.emr.models.supply_delivery import DeliveryOrder
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.fixtures.billing import credit_pharmacy_return, link_pharmacy_charge
from care.fixtures.cohort import stable_id
from care.fixtures.constants import SNOMED_ORAL_ROUTE
from care.fixtures.network import site_for_encounter

ADULT_AGE = 18


class Course(NamedTuple):
    stock: str
    label: str
    reason: str
    directions: str
    interval_hours: int
    days: int
    as_needed: bool
    home_dose: str
    history: str


KNEE_PAIN = Course(
    "paracetamol",
    "Knee pain relief",
    "Knee discomfort during walking",
    "One 500 mg tablet by mouth every eight hours as needed for knee pain for up to three days.",
    8,
    3,
    as_needed=True,
    home_dose="500 mg by mouth occasionally after a longer walk.",
    history="Patient brought the packet and could describe when the last tablet was taken.",
)
FEVER = Course(
    "paracetamol",
    "Fever symptom relief",
    "Discomfort with a recent febrile illness",
    "One 500 mg tablet by mouth every eight hours as needed for fever-related discomfort for up to two days.",
    8,
    2,
    as_needed=True,
    home_dose="500 mg by mouth as needed during the recent illness.",
    history="Patient confirmed the last dose and reported no other paracetamol-containing products.",
)
DIABETES = Course(
    "metformin",
    "Diabetes maintenance refill",
    "Established type 2 diabetes",
    "Continue one 500 mg tablet by mouth once daily with the evening meal. Supply for thirty days.",
    24,
    30,
    as_needed=False,
    home_dose="500 mg by mouth with the evening meal.",
    history="Patient confirmed the strength on the home strip and the usual evening dose.",
)
BLOOD_PRESSURE = Course(
    "amlodipine",
    "Blood pressure maintenance refill",
    "Established hypertension",
    "Continue one 5 mg tablet by mouth each morning. Supply for thirty days.",
    24,
    30,
    as_needed=False,
    home_dose="5 mg by mouth each morning.",
    history="Home medication card and morning dosing routine reviewed with the patient.",
)
WRIST_PAIN = Course(
    "ibuprofen",
    "Short course for wrist pain",
    "Wrist pain affecting daily activities",
    "One 400 mg tablet by mouth with food every twelve hours as needed for wrist pain for up to three days.",
    12,
    3,
    as_needed=True,
    home_dose="400 mg by mouth with food as needed for wrist discomfort.",
    history="Patient discussed the previous short course and confirmed they were no longer taking it.",
)

# Use the chart's clinical condition, including the original ten adopted encounters.
THERAPY_BY_CONDITION = {
    "30989003": KNEE_PAIN,
    "386661006": FEVER,
    "44054006": DIABETES,
    "38341003": BLOOD_PRESSURE,
    "247373008": WRIST_PAIN,
}


def visit_time(encounter, minutes):
    """Keep events inside a visit, including unusually short adopted encounters."""
    moment = datetime.fromisoformat(encounter.period["start"]) + timedelta(
        minutes=minutes
    )
    end = encounter.period.get("end")
    return min(moment, datetime.fromisoformat(end)) if end else moment


def reconcile(base, key, encounter, course, item, nurse, *, fatigue=False, minor=False):
    at = visit_time(encounter, 5)
    if minor:
        status, dose = "not_taken", None
        reason = "Caregiver medication reconciliation"
        note = "Caregiver reported no use of this adult-strength product."
    elif fatigue:
        status, dose = "completed", "One 500 mg tablet taken for an earlier headache."
        reason = "Prior headache, resolved"
        note = "Patient reported one occasional analgesic dose last week. Home medicines reviewed during the fatigue assessment; no new medicine prescribed."
    else:
        status = "completed" if course.as_needed else "active"
        dose, reason, note = course.home_dose, course.reason, course.history
    since = at - timedelta(days=7 if status == "completed" else 90)
    period = {"start": since.isoformat()}
    if status == "completed":
        period["end"] = (at - timedelta(days=1)).isoformat()
    if minor:
        period = {"start": at.isoformat()}
    row = base.put(
        "emr.MedicationStatement",
        f"home-med-{key}",
        encounter=encounter,
        patient=encounter.patient,
        medication=item.product.product_knowledge.code,
        status=status,
        reason=reason,
        dosage_text=dose,
        effective_period=period,
        information_source="related_person" if minor else "patient",
        note=note,
        created_by=nurse,
        updated_by=nurse,
    )
    base.stamp(row, at)


def directions(course, item):
    return [
        {
            "sequence": 1,
            "text": course.directions,
            "patient_instruction": course.directions,
            "as_needed_boolean": course.as_needed,
            "route": SNOMED_ORAL_ROUTE,
            "dose_and_rate": {
                "type": "ordered",
                "dose_quantity": {
                    "value": "1",
                    "unit": item.product.product_knowledge.base_unit,
                },
            },
            "timing": {
                "repeat": {
                    "frequency": 1,
                    "period": course.interval_hours,
                    "period_unit": "h",
                    "bounds_duration": {"value": course.days, "unit": "d"},
                }
            },
        }
    ]


def fill_state(index, encounter):
    # Only visits still in progress have collections waiting at the counter.
    if encounter.status != "in_progress":
        return "complete"
    return {
        2: "partial",
        6: "in_progress",
        9: "partial",
        10: "preparation",
        13: "in_progress",
    }.get(index % 18, "complete")


def write_prescription(base, key, encounter, course, doctor, status):
    at = visit_time(encounter, 15)
    prescription = base.put(
        "emr.MedicationRequestPrescription",
        f"rx-{key}",
        encounter=encounter,
        patient=encounter.patient,
        name=course.label,
        note=f"Reviewed home medicines. Indication: {course.reason.lower()}.",
        status=status,
        prescribed_by=doctor,
        alternate_identifier=(
            f"DEMO-ORDER-{key:04}" if isinstance(key, int) else f"DEMO-ORDER-{key}"
        ),
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(prescription, at)
    return prescription


def write_dispense(
    base,
    key,
    encounter,
    prescription,
    course,
    item,
    operator,
    state,
    *,
    collection=None,
):
    doctor, product = prescription.prescribed_by, item.product.product_knowledge
    at = visit_time(encounter, 15)
    instruction = directions(course, item)
    handed = state in ("complete", "partial")
    inpatient = encounter.encounter_class == "imp"
    category = "inpatient" if inpatient else "outpatient"
    request = base.put(
        "emr.MedicationRequest",
        f"med-{key}",
        encounter=encounter,
        patient=encounter.patient,
        prescription=prescription,
        requester=doctor,
        requested_product=product,
        medication=None,
        status=prescription.status,
        intent="order",
        category=category,
        priority="routine",
        do_not_perform=False,
        authored_on=at,
        dosage_instruction=instruction,
        note=course.reason,
        dispense_status=state if handed else "incomplete",
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(request, at)
    ready = visit_time(encounter, 24)
    handoff = visit_time(encounter, 31) if handed else None
    days_supplied = min(7, course.days) if state == "partial" else course.days
    if state == "partial":
        note = f"Initial {days_supplied}-day supply collected. Remainder of the {course.days}-day prescription pending."
    elif handed:
        note = (
            "Ward supply handed to the nursing team."
            if inpatient
            else "Label reviewed with the patient at collection."
        )
    else:
        note = (
            "Label prepared; awaiting collection."
            if state == "in_progress"
            else "Prescription received at the pharmacy counter."
        )
    order = collection or base.put(
        "emr.DispenseOrder",
        f"dispense-order-{key}",
        facility=encounter.facility,
        location=item.location,
        patient=encounter.patient,
        name=f"{course.label} · {encounter.patient.name}",
        status="completed"
        if handed
        else ("draft" if state == "preparation" else "in_progress"),
        note=note,
        alternate_identifier=(
            f"DEMO-RX-{key + 1001}" if isinstance(key, int) else f"DEMO-RX-{key}"
        ),
        created_by=operator,
        updated_by=operator,
    )
    base.stamp(order, ready)
    dispense = base.put(
        "emr.MedicationDispense",
        f"dispense-{key}",
        encounter=encounter,
        patient=encounter.patient,
        authorizing_request=request,
        order=order,
        item=item,
        location=item.location,
        status="completed" if handed else state,
        category=category,
        when_prepared=ready,
        when_handed_over=handoff,
        quantity=days_supplied * (24 // course.interval_hours),
        days_supply=days_supplied,
        dosage_instruction=instruction,
        note=note,
        substitution=None,
        created_by=operator,
        updated_by=operator,
    )
    base.stamp(dispense, ready)
    return dispense


def chart_administrations(base, key, dispense, course, nurse):
    """Record observed ward doses only when their time falls inside the visit."""
    if not dispense.when_handed_over or dispense.encounter.encounter_class != "imp":
        return False
    at = visit_time(dispense.encounter, 40)
    if not course.as_needed:
        # Continue the documented evening meal or morning regimen.
        hour = 18 if course.stock == "metformin" else 8
        at = at.astimezone(timezone.get_default_timezone()).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        if at < dispense.when_handed_over:
            at += timedelta(days=1)
    cutoff = base.at
    end = dispense.encounter.period.get("end")
    if end:
        cutoff = min(cutoff, datetime.fromisoformat(end))
    if at > cutoff:
        return False
    chart_dose(base, key, dispense, course, nurse, at)
    following = at + timedelta(hours=course.interval_hours)
    if following <= cutoff and dispense.quantity > 1:
        chart_dose(base, f"{key}-next", dispense, course, nurse, following)
    return True


def chart_dose(base, key, dispense, course, nurse, at):
    instruction = dispense.dosage_instruction[0]
    row = base.put(
        "emr.MedicationAdministration",
        f"mar-{key}",
        patient=dispense.patient,
        encounter=dispense.encounter,
        request=dispense.authorizing_request,
        administered_product=dispense.item.product.product_knowledge,
        category="inpatient",
        status="completed",
        # CARE permits exactly one medication source. The product is the source;
        # the separate non-null JSON column uses its model default.
        medication={},
        performer=[{"actor": str(nurse.external_id), "function": "performer"}],
        authored_on=dispense.authorizing_request.authored_on,
        occurrence_period_start=at,
        occurrence_period_end=at,
        recorded=at,
        dosage={
            "route": instruction["route"],
            "dose": instruction["dose_and_rate"]["dose_quantity"],
        },
        note=f"Patient reported {course.reason.lower()}; one dose given from the labelled supply."
        if course.as_needed
        else "Scheduled dose given from the labelled supply and signed at the bedside.",
        created_by=nurse,
        updated_by=nurse,
    )
    base.stamp(row, at)


def record_return(base, key, dispense, operator, *, accepted):
    at = dispense.when_handed_over + timedelta(hours=2)
    order = base.put(
        "emr.DeliveryOrder",
        f"return-{key}",
        name=f"Patient return · {dispense.patient.name}",
        note="One unused, individually sealed dose returned from this dispensing. Matching lot verified."
        if accepted
        else "Patient presented one sealed dose; lot and condition awaiting verification.",
        destination=dispense.location,
        patient=dispense.patient,
        status="completed" if accepted else "draft",
        created_by=operator,
        updated_by=operator,
    )
    base.stamp(order, at)
    line = base.put(
        "emr.SupplyDelivery",
        f"return-line-{key}",
        order=order,
        status="completed" if accepted else "in_progress",
        supplied_item=dispense.item.product,
        supplied_inventory_item=dispense.item,
        delivery_type="product",
        supplied_item_condition="normal",
        supplied_item_quantity=1,
        created_by=operator,
        updated_by=operator,
    )
    base.stamp(line, at)
    if accepted:
        credit_pharmacy_return(
            base, key, dispense, order, line.supplied_item_quantity, at
        )


def record_coexisting_treatment(
    base, index, course, stock, encounter, dispense, state, doctor, nurse, operator
):
    at = visit_time(encounter, 0)
    rx = dispense.authorizing_request.prescription
    second = BLOOD_PRESSURE if course == DIABETES else DIABETES
    code, label = (
        ("38341003", "Hypertensive disorder")
        if second == BLOOD_PRESSURE
        else ("44054006", "Type 2 diabetes mellitus")
    )
    condition = base.put(
        "emr.Condition",
        f"coexisting-condition-{index}",
        patient=encounter.patient,
        encounter=encounter,
        code={
            "system": "http://snomed.info/sct",
            "code": code,
            "display": label,
        },
        clinical_status="active",
        verification_status="confirmed",
        category="chronic_condition",
        onset={"onset_datetime": (at - timedelta(days=365)).isoformat()},
        recorded_date=at,
        note="Established coexisting condition reviewed against the home medication record.",
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(condition, at)
    second_key = f"{index}-maintenance"
    second_item = stock[second.stock]
    reconcile(base, second_key, encounter, second, second_item, nurse)
    second_dispense = write_dispense(
        base,
        second_key,
        encounter,
        rx,
        second,
        second_item,
        operator,
        state,
        collection=dispense.order,
    )
    link_pharmacy_charge(
        base, second_key, second_dispense, second_dispense.when_prepared
    )
    chart_administrations(base, second_key, second_dispense, second, nurse)
    return second_item.pk


def retire_legacy_rows(base, unused):
    # A previous fixture version reserved arbitrary lots and returned a dose from
    # every completed fill. Only its exact generated IDs are eligible for retirement.
    if not base.cohort_exists:
        return
    for model, prefix, indices in unused:
        ids = [stable_id(model, f"{prefix}-{i}") for i in indices]
        if ids:
            apps.get_model(model).objects.filter(external_id__in=ids).update(
                deleted=True
            )


def load_medication_history(base):
    all_indices = set(range(len(base.encounters)))
    # A user may have finalized a previous fixture's stock return. Keep its
    # posted invoice, original lot, authorizing prescription and ledger intact.
    old_returns = {
        stable_id("emr.DeliveryOrder", f"return-{i}"): i for i in all_indices
    }
    protected = {
        old_returns[order_id]
        for order_id, invoice_id in DeliveryOrder.objects.filter(
            external_id__in=old_returns, patient_invoice__isnull=False
        ).values_list("external_id", "patient_invoice__external_id")
        if invoice_id
        != stable_id("emr.Invoice", f"pharmacy-credit-{old_returns[order_id]}")
    }
    former_ids = {
        stable_id("emr.MedicationDispense", f"dispense-{i}"): i for i in all_indices
    }
    protected.update(
        former_ids[dispense_id]
        for dispense_id, charge_id in MedicationDispense.objects.filter(
            external_id__in=former_ids, charge_item__isnull=False
        ).values_list("external_id", "charge_item__external_id")
        if charge_id
        != stable_id("emr.ChargeItem", f"pharmacy-issue-{former_ids[dispense_id]}")
    )
    editable = all_indices - protected
    ordered, administered, returns = set(), set(), set()
    # Recalculating former lots matters when upgrading a site previously seeded
    # with a generic substitute. Other patients' or operators' dispenses are untouched.
    stock_ids = set(
        MedicationDispense.objects.filter(external_id__in=former_ids).values_list(
            "item_id", flat=True
        )
    )
    for index, encounter in enumerate(base.encounters):
        facility_index = site_for_encounter(base, encounter)
        doctor, nurse, operator = base.staff[
            1 + 6 * facility_index : 4 + 6 * facility_index
        ]
        stock = base.pharmacy_stock[facility_index]
        course = THERAPY_BY_CONDITION.get(base.conditions[index].code["code"])
        item = stock[(course or KNEE_PAIN).stock]
        at = visit_time(encounter, 0)
        dob = encounter.patient.date_of_birth
        minor = bool(dob and relativedelta(at.date(), dob).years < ADULT_AGE)
        reconcile(
            base,
            index,
            encounter,
            course or KNEE_PAIN,
            item,
            nurse,
            fatigue=course is None,
            minor=minor,
        )
        if not course or minor:
            continue

        prior = base.prior_encounters.get(index)
        if prior and (
            not dob
            or relativedelta(visit_time(prior, 0).date(), dob).years >= ADULT_AGE
        ):
            previous_key = f"prior-{index}"
            previous = write_prescription(
                base, previous_key, prior, course, doctor, "completed"
            )
            write_dispense(
                base, previous_key, prior, previous, course, item, operator, "complete"
            )
            stock_ids.add(item.pk)

        key = f"review-{index}" if index in protected else index
        state = fill_state(index, encounter)
        status = (
            "completed"
            if course.as_needed
            and at + timedelta(days=course.days) <= base.at
            and state == "complete"
            else "active"
        )
        rx = write_prescription(base, key, encounter, course, doctor, status)
        dispense = write_dispense(
            base, key, encounter, rx, course, item, operator, state
        )
        link_pharmacy_charge(base, key, dispense, dispense.when_prepared)
        stock_ids.add(item.pk)
        ordered.add(index)
        if chart_administrations(base, key, dispense, course, nurse):
            administered.add(index)

        if course in (DIABETES, BLOOD_PRESSURE) and index % 12 in (2, 9):
            stock_ids.add(
                record_coexisting_treatment(
                    base,
                    index,
                    course,
                    stock,
                    encounter,
                    dispense,
                    state,
                    doctor,
                    nurse,
                    operator,
                )
            )
        if dispense.when_handed_over and index % 18 in (0, 4):
            record_return(base, key, dispense, operator, accepted=index % 18 == 0)
            returns.add(index)

    retire_legacy_rows(
        base,
        [
            ("emr.MedicationRequestPrescription", "rx", editable - ordered),
            ("emr.MedicationRequest", "med", editable - ordered),
            ("emr.DispenseOrder", "dispense-order", editable - ordered),
            ("emr.MedicationDispense", "dispense", editable - ordered),
            ("emr.MedicationAdministration", "mar", editable - administered),
            ("emr.SupplyDelivery", "return-line", editable - returns),
            ("emr.DeliveryOrder", "return", editable - returns),
        ],
    )
    for item in InventoryItem.objects.filter(pk__in=stock_ids).select_related(
        "product", "location"
    ):
        sync_inventory_item(inventory_item=item)
        if item.net_content < 0:
            message = f"Insufficient dispensing stock for lot {item.product.batch['lot_number']}"
            raise ValueError(message)

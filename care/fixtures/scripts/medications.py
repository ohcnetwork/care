"""Medication reconciliation, prescribing and pharmacy records for the clinic visits."""

from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta
from django.apps import apps
from django.utils import timezone

from care.emr.models.inventory_item import InventoryItem
from care.emr.models.medication_administration import MedicationAdministration
from care.emr.models.medication_dispense import MedicationDispense
from care.emr.models.medication_statement import MedicationStatement
from care.emr.models.supply_delivery import DeliveryOrder
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.fixtures.constants import ACTUATION, GRAM, MILLIGRAM, UCUM_ML
from care.fixtures.scripts.billing import (
    credit_pharmacy_return,
    link_pharmacy_charge,
    prior_visit_account,
    retire_unissued_pharmacy_charges,
)
from care.fixtures.scripts.casebook import (
    BLOOD_PRESSURE,
    DIABETES,
    KNEE_PAIN,
    THERAPY_BY_CONDITION,
)
from care.fixtures.scripts.cohort import stable_id
from care.fixtures.scripts.network import attending_clinician, site_for_encounter

ADULT_AGE = 18
SHORT_COURSE_DAYS = 14
FATIGUE_CODE = "84229001"


def visit_time(encounter, minutes):
    """Keep events inside a visit, including unusually short adopted encounters."""
    moment = datetime.fromisoformat(encounter.period["start"]) + timedelta(
        minutes=minutes
    )
    end = encounter.period.get("end")
    return min(moment, datetime.fromisoformat(end)) if end else moment


def reconcile(base, key, encounter, course, item, nurse, *, fatigue=False):
    at = visit_time(encounter, 5)
    if fatigue:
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
    row = base.put(
        MedicationStatement,
        f"home-med-{key}",
        encounter=encounter,
        patient=encounter.patient,
        medication=item.product.product_knowledge.code,
        status=status,
        reason=reason,
        dosage_text=dose,
        effective_period=period,
        information_source="patient",
        note=note,
        created_by=nurse,
        updated_by=nurse,
    )
    base.stamp(row, at)


# The unit issued from stock and the quantity administered can be different.
DOSE_QUANTITIES = {
    "salbutamol": ("2", ACTUATION),
    "ceftriaxone": ("1", GRAM),
    "saline-infusion": ("500", UCUM_ML),
    "enoxaparin": ("40", MILLIGRAM),
}


def adult_at_visit(encounter):
    patient = encounter.patient
    born = patient.date_of_birth
    if born is None and patient.year_of_birth:
        born = date(patient.year_of_birth, 12, 31)
    return bool(
        born and relativedelta(visit_time(encounter, 0).date(), born).years >= ADULT_AGE
    )


def directions(course, item):
    value, unit = DOSE_QUANTITIES.get(
        course.stock, ("1", item.product.product_knowledge.base_unit)
    )
    instruction = {
        "sequence": 1,
        "text": course.directions,
        "patient_instruction": course.directions,
        "as_needed_boolean": course.as_needed,
        "route": course.route,
        "dose_and_rate": {
            "type": "ordered",
            "dose_quantity": {
                "value": value,
                "unit": unit,
            },
        },
    }
    # CARE's fixed-frequency timing cannot encode a dose after each loose stool
    # or a one-off repeat if a migraine recurs. Keep those directions verbatim.
    if course.stock not in {"ors", "sumatriptan"}:
        instruction["timing"] = {
            "repeat": {
                "frequency": 1,
                "period": course.interval_hours,
                "period_unit": "h",
                "bounds_duration": {"value": course.days, "unit": "d"},
            }
        }
    return [instruction]


def fill_state(index, encounter, course):
    # Only visits still in progress have collections waiting at the counter.
    if encounter.status != "in_progress" or encounter.encounter_class == "imp":
        return "complete"
    state = {
        2: "partial",
        6: "in_progress",
        9: "partial",
        10: "preparation",
        13: "in_progress",
    }.get(index % 18, "complete")
    if state == "partial" and (course.units or course.days == 1):
        return "complete"
    return state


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
    at = prescription.created_date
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
    days_supplied = (
        min(7, max(1, course.days // 2)) if state == "partial" else course.days
    )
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
        quantity=course.units or days_supplied * (24 // course.interval_hours),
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
    admitted = datetime.fromisoformat(dispense.encounter.period["start"])
    at = admitted + timedelta(minutes=40)
    if course.stock == "enoxaparin":
        # The fixture's hip surgery is on admission day. This is a postoperative dose.
        at = admitted + timedelta(hours=15)
    elif course.home_dose and not course.as_needed:
        hour = 18 if course.stock in {"metformin", "atorvastatin", "cetirizine"} else 8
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
    if not course.as_needed:
        for dose in range(1, int(dispense.quantity)):
            following = at + timedelta(hours=course.interval_hours * dose)
            if following > cutoff:
                break
            suffix = "next" if dose == 1 else dose + 1
            chart_dose(base, f"{key}-{suffix}", dispense, course, nurse, following)
    return True


def chart_dose(base, key, dispense, course, nurse, at):
    instruction = dispense.dosage_instruction[0]
    row = base.put(
        MedicationAdministration,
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
    # A return without a mapped billing account stays at the counter for review.
    accepted = accepted and dispense.encounter_id in base.visit_accounts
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


def protected_dispensings(all_indices, former_ids):
    # Retain stock and prescription history for posted sales and operator charges.
    protected, completed, stock_ids = set(), set(), set()
    for dispense in MedicationDispense.objects.filter(
        external_id__in=former_ids
    ).select_related("charge_item"):
        key = former_ids[dispense.external_id]
        stock_ids.add(dispense.item_id)
        if dispense.status == "completed":
            completed.add(key)
        charge = dispense.charge_item
        if charge and (
            charge.paid_invoice_id
            or charge.external_id
            != stable_id("emr.ChargeItem", f"pharmacy-issue-{key}")
            or charge.status != "billable"
        ):
            protected.add(key)
    old_returns = {
        stable_id("emr.DeliveryOrder", f"return-{i}"): i for i in all_indices
    }
    protected_returns = set()
    for order in DeliveryOrder.objects.filter(
        external_id__in=old_returns
    ).select_related("patient_invoice"):
        index = old_returns[order.external_id]
        if order.patient_invoice_id or order.status in {
            "entered_in_error",
            "abandoned",
        }:
            protected_returns.add(index)
        if order.patient_invoice_id and order.patient_invoice.external_id != stable_id(
            "emr.Invoice", f"pharmacy-credit-{index}"
        ):
            protected.add(index)
    return protected, protected_returns, completed, stock_ids


def record_prior_refill(base, index, prior, course, item, operator):
    previous_key = f"prior-{index}"
    previous = write_prescription(
        base,
        previous_key,
        prior,
        course,
        attending_clinician(base, prior),
        "completed",
    )
    prior_visit_account(base, prior)
    earlier_dispense = write_dispense(
        base, previous_key, prior, previous, course, item, operator, "complete"
    )
    link_pharmacy_charge(
        base, previous_key, earlier_dispense, earlier_dispense.when_prepared
    )


def load_medication_history(base):
    all_indices = set(range(len(base.encounters)))
    former_ids = {
        stable_id("emr.MedicationDispense", f"dispense-{key}"): key
        for i in all_indices
        for key in (i, f"prior-{i}", f"{i}-maintenance")
    }
    protected, protected_returns, completed, stock_ids = protected_dispensings(
        all_indices, former_ids
    )
    editable = all_indices - protected
    # Dispensed stock and completed returns still belong in the historical record
    # when a corrected date of birth makes the adult regimen ineligible.
    retirable = editable - completed - protected_returns
    ordered, administered, returns = set(), set(), set()
    for index, encounter in enumerate(base.encounters):
        facility_index = site_for_encounter(base, encounter)
        doctor = attending_clinician(base, encounter)
        nurse = base.staff[2 + 6 * facility_index]
        operator = base.pharmacists[facility_index]
        stock = base.pharmacy_stock[facility_index]
        code = base.conditions[index].code["code"]
        course = THERAPY_BY_CONDITION.get(code)
        if course is None and code != FATIGUE_CODE:
            continue
        item = stock[(course or KNEE_PAIN).stock]
        at = visit_time(encounter, 0)
        # Home medicines are reconciled for long-term and as-needed treatment.
        # A new acute course has no history to reconcile.
        if not adult_at_visit(encounter):
            continue
        if course is None or course.home_dose:
            reconcile(
                base,
                index,
                encounter,
                course or KNEE_PAIN,
                item,
                nurse,
                fatigue=course is None,
            )
        if not course:
            continue

        prior = base.prior_encounters.get(index)
        if (
            prior
            and base.cases[index].chronic
            and course.home_dose
            and adult_at_visit(prior)
            and f"prior-{index}" not in protected
        ):
            record_prior_refill(base, index, prior, course, item, operator)
            stock_ids.add(item.pk)

        if index not in editable:
            continue
        state = fill_state(index, encounter, course)
        status = (
            "completed"
            if (course.as_needed or course.days <= SHORT_COURSE_DAYS)
            and at + timedelta(days=course.days) <= base.at
            and state == "complete"
            else "active"
        )
        rx = write_prescription(base, index, encounter, course, doctor, status)
        dispense = write_dispense(
            base, index, encounter, rx, course, item, operator, state
        )
        link_pharmacy_charge(base, index, dispense, dispense.when_prepared)
        stock_ids.add(item.pk)
        ordered.add(index)
        if chart_administrations(base, index, dispense, course, nurse):
            administered.add(index)

        if (
            course in (DIABETES, BLOOD_PRESSURE)
            and index % 12 in (2, 9)
            and f"{index}-maintenance" not in protected
        ):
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
        if (
            index not in protected_returns
            and dispense.when_handed_over
            and dispense.when_handed_over + timedelta(hours=2) <= base.at
            and encounter.encounter_class == "amb"
            and item.product.product_knowledge.base_unit["code"]
            in {"{tbl}", "{Capsule}"}
            and dispense.quantity > 1
            and index % 18 in (0, 4)
        ):
            record_return(base, index, dispense, operator, accepted=index % 18 == 0)
            returns.add(index)

    retire_legacy_rows(
        base,
        [
            ("emr.MedicationRequestPrescription", "rx", retirable - ordered),
            ("emr.MedicationRequest", "med", retirable - ordered),
            ("emr.DispenseOrder", "dispense-order", retirable - ordered),
            ("emr.MedicationDispense", "dispense", retirable - ordered),
            ("emr.MedicationAdministration", "mar", retirable - administered),
            (
                "emr.SupplyDelivery",
                "return-line",
                editable - protected_returns - returns,
            ),
            ("emr.DeliveryOrder", "return", editable - protected_returns - returns),
        ],
    )
    retire_unissued_pharmacy_charges(base, retirable - ordered)
    for item in InventoryItem.objects.filter(pk__in=stock_ids).select_related(
        "product", "location"
    ):
        sync_inventory_item(inventory_item=item)
        if item.net_content < 0:
            message = f"Insufficient dispensing stock for lot {item.product.batch['lot_number']}"
            raise ValueError(message)

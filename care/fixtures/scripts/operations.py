"""Appointment, stock and dispensing scenarios for the shared fixture cohort."""

from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple
from uuid import UUID

from care.emr.models.account import Account
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.inventory_item import InventoryItem
from care.emr.models.product import Product
from care.emr.models.product_knowledge import ProductKnowledge
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.scheduling.schedule import Schedule
from care.emr.models.scheduling.token import TokenSubQueue
from care.emr.models.supply_delivery import DeliveryOrder
from care.emr.resources.account.sync_items import sync_account_items
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.emr.resources.charge_item.spec import ChargeItemResourceOptions
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.emr.resources.scheduling.slot.spec import CANCELLED_STATUS_CHOICES
from care.fixtures.base import slugify
from care.fixtures.constants import INVENTORY_ITEMS
from care.fixtures.scripts.casebook import THERAPY_BY_CONDITION, units_supplied
from care.fixtures.scripts.clinical import age_at, vital_signs
from care.fixtures.scripts.cohort import stable_id
from care.fixtures.scripts.network import fill_missing


def _care_team_member(doctor):
    return {
        "user_id": doctor.pk,
        "role": {
            "system": "http://snomed.info/sct",
            "code": "158965000",
            "display": "Medical practitioner",
        },
    }


STOCK_APPOINTMENT_NOTES = (
    "Review the home blood pressure record with the General Medicine team.",
    "Follow-up for wrist movement and return to daily activities.",
    "Review recent laboratory results and ongoing fatigue.",
)


CLINIC_DAYS = (0, 1, -1, -2)
MORNING_SLOTS = 16


def _sync_booking_encounter(booking):
    """Carry an attended encounter's actual disposition through to its queue."""
    encounter = booking.associated_encounter
    if not encounter or booking.status in CANCELLED_STATUS_CHOICES:
        return
    states = {
        "in_progress": ("in_consultation", "IN_PROGRESS"),
        "completed": ("fulfilled", "FULFILLED"),
        "discharged": ("fulfilled", "FULFILLED"),
        "discontinued": ("fulfilled", "FULFILLED"),
        "cancelled": ("cancelled", "CANCELLED"),
        "entered_in_error": ("entered_in_error", "ENTERED_IN_ERROR"),
    }.get(encounter.status)
    if not states:
        return
    booking_status, token_status = states
    if booking.status != booking_status:
        booking.status = booking_status
        booking.save(update_fields=["status"])
    token = booking.token
    if token:
        if token.status != token_status or token.is_next:
            token.status, token.is_next = token_status, False
            token.save(update_fields=["status", "is_next"])
        if token_status != "IN_PROGRESS" and token.sub_queue_id:
            TokenSubQueue.objects.filter(
                pk=token.sub_queue_id, current_token=token
            ).update(current_token=None)


class _ClinicBookings(NamedTuple):
    patient_days: set[tuple[date, int]]
    allocations: Counter[UUID]
    fixture_ids: set[UUID]
    assigned_patients: set[int]


def _existing_bookings(base, fi):
    """Reserve every occupied slot and keep each fixture booking with its patient."""
    owned = TokenBooking.objects.select_related("associated_encounter", "token").filter(
        external_id__in=[
            stable_id("emr.TokenBooking", f"booking-{fi}-{clinic}-{day}-{slot}")
            for clinic in range(2)
            for day in CLINIC_DAYS
            for slot in range(MORNING_SLOTS)
        ]
    )
    retained, assigned = set(), set()
    for booking in owned:
        _sync_booking_encounter(booking)
        retained.add(booking.external_id)
        assigned.add(booking.patient_id)
    occupied = TokenBooking.objects.filter(
        token_slot__start_datetime__gte=(base.at - timedelta(days=2)).replace(
            hour=0, minute=0
        ),
        token_slot__start_datetime__lt=(base.at + timedelta(days=2)).replace(
            hour=0, minute=0
        ),
    ).exclude(status__in=CANCELLED_STATUS_CHOICES)
    patients, allocations = set(), Counter()
    for start, patient_id, slot in occupied.values_list(
        "token_slot__start_datetime", "patient_id", "token_slot__external_id"
    ):
        patients.add((start.astimezone(base.at.tzinfo).date(), patient_id))
        allocations[slot] += 1
    return _ClinicBookings(patients, allocations, retained, assigned)


def _extend_stock_schedule(base, doctor, questionnaire_id, tariffs):
    facility = base.facilities[0]
    # The original fixture booked patients into this practitioner's schedule.
    # Add the new defaults directly, preserving bookings, slots and its identity.
    original = Schedule.objects.filter(
        resource__facility=facility,
        resource__user=base.anchors["users"]["Doctor"],
        name="Doctor Consultation Schedule",
    )
    for schedule in original:
        fill_missing(
            schedule,
            {
                "encounter_type": "amb",
                "organizations": [base.teams[0][0].pk],
                "questionnaire_id": questionnaire_id,
                "charge_item_definition": tariffs["outpatient-consultation"],
                "care_team": [_care_team_member(doctor)],
            },
        )
    # Replace the old three placeholder notes only on their original bookings.
    for number, ((patient, _), note) in enumerate(
        zip(base.anchors["visits"], STOCK_APPOINTMENT_NOTES, strict=False), start=1
    ):
        TokenBooking.objects.filter(
            patient=patient,
            token_slot__availability__schedule__in=original,
            note=f"Auto-booked fixture appointment {number}",
        ).update(note=note)


def _booking_charge(base, booking, schedule, booked_at):
    """Charge once at booking, using CARE's patient/facility account and pricing rules."""
    if booking.charge_item_id:
        return
    tariff = schedule.charge_item_definition
    patient = booking.patient
    facility = schedule.resource.facility
    account = Account.objects.filter(
        patient=patient, facility=facility, status="active", billing_status="open"
    ).first()
    if account is None:
        account = base.put(
            "emr.Account",
            f"booking-account-{booking.external_id}",
            patient=patient,
            facility=facility,
            name=f"{patient.name} {booked_at.date()}",
            status="active",
            billing_status="open",
            service_period={"start": booked_at.isoformat()},
        )
        base.stamp(account, booked_at)
    charge = apply_charge_item_definition(
        tariff, patient, facility, account=account, quantity=1
    )
    charge.external_id = stable_id("emr.ChargeItem", f"booking-{booking.external_id}")
    charge.service_resource = ChargeItemResourceOptions.appointment.value
    charge.service_resource_id = str(booking.external_id)
    charge.created_by = charge.updated_by = booking.booked_by
    charge.save()
    base.stamp(charge, booked_at)
    booking.charge_item = charge
    booking.save(update_fields=["charge_item"])
    sync_account_items(account)
    account.save(update_fields=["total_billable_charge_items"])


def _booking_status(day_offset, slot_index, patient_index):
    if day_offset < 0:
        return "noshow" if patient_index % 9 == 0 else "fulfilled"
    if day_offset > 0:
        return "booked"
    # At 09:30 the 09:15 patient is being seen, with the next patients waiting.
    return (
        ["fulfilled"] * 5
        + ["in_consultation", "checked_in", "arrived"]
        + ["booked"] * 4
    )[slot_index]


def _new_bookings(base, partition, sequence, day, key, existing):
    day_offset = CLINIC_DAYS[sequence]
    booked_slots = 6 if day_offset > 0 else 12
    open_slots = []
    for slot in range(booked_slots):
        slot_key = f"{key}-{day_offset}-{slot}"
        if (
            not existing.allocations[stable_id("emr.TokenSlot", f"slot-{slot_key}")]
            and stable_id("emr.TokenBooking", f"booking-{slot_key}")
            not in existing.fixture_ids
        ):
            open_slots.append(slot)
    patients = partition[sequence :: len(CLINIC_DAYS)][:booked_slots]
    first_slot = day.replace(hour=8, minute=0)
    bookings = {}
    for index, i in enumerate(patients):
        patient = base.patients[i]
        if (
            not open_slots
            or patient.pk in existing.assigned_patients
            or (day.date(), patient.pk) in existing.patient_days
            or datetime.fromisoformat(base.encounters[i].period["end"]) >= first_slot
            or base.conditions[i].recorded_date > first_slot
        ):
            continue
        preferred = index * booked_slots // len(patients)
        slot = preferred if preferred in open_slots else open_slots[0]
        open_slots.remove(slot)
        bookings[slot] = i
    return bookings


def load_clinic_sessions(base, fi):
    """Schedule location clinics around the real visits at each facility."""
    facility = base.facilities[fi]
    doctor = base.staff[1 + fi * 6]
    tariffs = base.visit_tariffs[facility.pk]
    questionnaire_id = str(base.visit_questionnaires[facility.pk].external_id)
    # Book return visits after the previous encounter has closed.
    site_visits = [
        i
        for i, encounter in enumerate(base.encounters)
        if encounter.facility_id == facility.pk
        and not base.stays[i]
        and encounter.status == "completed"
        and encounter.period.get("end")
    ]
    if fi == 0:
        _extend_stock_schedule(base, doctor, questionnaire_id, tariffs)
        # The stock practitioner keeps their own clinic while the second doctor runs OPD.
        doctor = base.specialists[fi]["General Medicine"]
    category = base.put(
        "emr.TokenCategory",
        f"token-routine-{fi}",
        facility=facility,
        resource_type="location",
        name="Scheduled visits",
        shorthand="OP",
        default=True,
    )
    _consultant_clinics(base, fi, tariffs)
    available = [
        {"day_of_week": day, "start_time": "08:00:00", "end_time": "12:00:00"}
        for day in range(7)
    ]
    existing = _existing_bookings(base, fi)
    chronic_clinic = "Cardiology" not in base.specialists[fi]
    specialty_visits = {
        i
        for i in site_visits
        if (
            base.cases[i].chronic
            if chronic_clinic
            else base.cases[i].code in {"38341003", "55822004"}
        )
    }
    for clinic in range(2):
        key = f"{fi}-{clinic}"
        title = (
            "Outpatient clinic",
            "Chronic disease review" if chronic_clinic else "Specialty review",
        )[clinic]
        clinician = (
            base.specialists[fi]["General Medicine" if chronic_clinic else "Cardiology"]
            if clinic
            else doctor
        )
        resource = base.put(
            "emr.SchedulableResource",
            f"resource-{key}",
            facility=facility,
            resource_type="location",
            location=base.locations[fi][clinic],
        )
        schedule = base.put(
            "emr.Schedule",
            f"schedule-{key}",
            name=f"{title} · morning sessions",
            resource=resource,
            valid_from=base.at - timedelta(days=42),
            valid_to=base.at + timedelta(days=35),
            organizations=[base.teams[fi][clinic].pk],
            care_team=[_care_team_member(clinician)],
            encounter_type="amb",
            is_public=clinic == 0,
            charge_item_definition=tariffs[
                "specialty-review"
                if clinic and not chronic_clinic
                else "outpatient-consultation"
            ],
            revisit_allowed_days=14,
            revisit_charge_item_definition=tariffs["follow-up"],
            questionnaire_id=questionnaire_id if clinic == 0 else None,
        )
        availability = base.put(
            "emr.Availability",
            f"availability-{key}",
            schedule=schedule,
            name="Morning appointments",
            slot_type="appointment",
            slot_size_in_minutes=15,
            tokens_per_slot=1,
            create_tokens=True,
            availability=available,
        )
        service_point = base.put(
            "emr.TokenSubQueue",
            f"service-point-{key}",
            facility=facility,
            resource=resource,
            name=f"{title} desk",
            status="active",
            initial_fields={"current_token": None},
        )
        queue = base.put(
            "emr.TokenQueue",
            f"queue-{key}",
            facility=facility,
            resource=resource,
            name=title,
            is_primary=True,
            date=base.at.date(),
        )
        partition = [i for i in site_visits if (i in specialty_visits) == bool(clinic)]
        # Each patient occupies at most one slot across the four clinic days.
        for sequence, day_offset in enumerate(CLINIC_DAYS):
            day = base.at + timedelta(days=day_offset)
            bookings = _new_bookings(base, partition, sequence, day, key, existing)
            for slot_index in range(MORNING_SLOTS):
                start = day.replace(hour=8, minute=0) + timedelta(
                    minutes=slot_index * 15
                )
                slot_key = f"{key}-{day_offset}-{slot_index}"
                reserved = existing.allocations[
                    stable_id("emr.TokenSlot", f"slot-{slot_key}")
                ]
                slot = base.put(
                    "emr.TokenSlot",
                    f"slot-{slot_key}",
                    resource=resource,
                    availability=availability,
                    start_datetime=start,
                    end_datetime=start + timedelta(minutes=15),
                    allocated=reserved + int(slot_index in bookings),
                )
                if slot_index not in bookings:
                    continue
                i = bookings[slot_index]
                status = _booking_status(day_offset, slot_index, i)
                booking = base.put(
                    "emr.TokenBooking",
                    f"booking-{slot_key}",
                    token_slot=slot,
                    patient=base.patients[i],
                    booked_by=base.staff[4 + fi * 6],
                    created_by=base.staff[4 + fi * 6],
                    updated_by=base.staff[4 + fi * 6],
                    status=status,
                    note=base.conditions[i].note,
                    token=None,
                    associated_encounter=None,
                )
                booked_at = max(
                    datetime.fromisoformat(base.encounters[i].period["end"]),
                    start - timedelta(days=2, minutes=5 + slot_index),
                )
                base.stamp(booking, booked_at)
                type(booking).objects.filter(pk=booking.pk).update(booked_on=booked_at)
                _booking_charge(base, booking, schedule, booked_at)
                if status in ("fulfilled", "in_consultation"):
                    _appointment_visit(
                        base, fi, clinic, slot_key, i, booking, start, clinician
                    )
                if day_offset == 0 and status != "booked":
                    token_status = {
                        "fulfilled": "FULFILLED",
                        "in_consultation": "IN_PROGRESS",
                    }.get(status, "CREATED")
                    token = base.put(
                        "emr.Token",
                        f"token-{slot_key}",
                        facility=facility,
                        patient=base.patients[i],
                        queue=queue,
                        category=category,
                        sub_queue=service_point,
                        booking=booking,
                        number=slot_index + 1,
                        status=token_status,
                        is_next=status == "checked_in",
                    )
                    base.stamp(token, min(start - timedelta(minutes=10), base.at))
                    type(booking).objects.filter(pk=booking.pk).update(token=token)
                    if token_status == "IN_PROGRESS":
                        type(service_point).objects.filter(
                            pk=service_point.pk, current_token__isnull=True
                        ).update(current_token=token)


def _appointment_visit(base, fi, clinic, slot_key, i, booking, start, doctor):
    """Record a consultation in the same slot as the attended appointment."""
    patient, case, nurse = base.patients[i], base.cases[i], base.staff[2 + fi * 6]
    done = booking.status == "fulfilled"
    end = start + timedelta(minutes=15)
    history = [{"status": "in_progress", "moved_at": start.isoformat()}]
    if done:
        history.append({"status": "completed", "moved_at": end.isoformat()})
    visit, created = base.put_with_status(
        "emr.Encounter",
        f"today-visit-{slot_key}",
        patient=patient,
        facility=base.facilities[fi],
        appointment=booking,
        care_team=[_care_team_member(doctor)],
        external_identifier=f"OPD-{fi + 1}{clinic}-{start:%Y%m%d-%H%M}",
        initial_fields={
            "status": "completed" if done else "in_progress",
            "encounter_class": "amb",
            "priority": "routine",
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat() if done else None,
            },
            "status_history": {"history": history},
        },
        created_by=nurse,
        updated_by=doctor,
    )
    if created:
        base.stamp(visit, start)
    base.put(
        "emr.EncounterOrganization",
        f"today-team-{slot_key}",
        encounter=visit,
        organization=base.teams[fi][clinic],
    )
    type(booking).objects.filter(pk=booking.pk).update(associated_encounter=visit)
    vitals = vital_signs(i, age_at(patient, start.date()))
    readings = (
        ("8867-4", "Heart rate", vitals["pulse"], "/min", "beats/min"),
        ("8480-6", "Systolic blood pressure", vitals["systolic"], "mm[Hg]", "mmHg"),
        ("8462-4", "Diastolic blood pressure", vitals["diastolic"], "mm[Hg]", "mmHg"),
        ("8310-5", "Body temperature", vitals["temperature"], "Cel", "°C"),
    )
    for code, display, value, unit, unit_display in readings:
        vital = base.put(
            "emr.Observation",
            f"today-{slot_key}-{code}",
            patient=patient,
            encounter=visit,
            status="final",
            value_type="quantity",
            value={
                "value": str(value),
                "unit": {
                    "system": "http://unitsofmeasure.org",
                    "code": unit,
                    "display": unit_display,
                },
            },
            subject_type="encounter",
            subject_id=visit.external_id,
            effective_datetime=start + timedelta(minutes=2),
            main_code={"system": "http://loinc.org", "code": code, "display": display},
            category={
                "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                "code": "vital-signs",
                "display": "Vital Signs",
            },
            performer={"type": "user", "id": str(nurse.external_id)},
            data_entered_by=nurse,
            created_by=nurse,
            updated_by=nurse,
            note="",
        )
        base.stamp(vital, start + timedelta(minutes=2))
    review = base.put(
        "emr.Condition",
        f"today-condition-{slot_key}",
        patient=patient,
        encounter=visit,
        clinical_status="active" if case.chronic or not done else "resolved",
        verification_status="confirmed",
        category="chronic_condition" if case.chronic else "encounter_diagnosis",
        severity=case.severity,
        onset=base.conditions[i].onset,
        recorded_date=start + timedelta(minutes=8),
        code=base.conditions[i].code,
        body_site=base.conditions[i].body_site,
        note=f"Follow-up for {case.label.lower()}. "
        + ("Ongoing care plan reviewed." if case.chronic else "Symptoms reassessed."),
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(review, start + timedelta(minutes=8))


def _consultant_clinics(base, fi, tariffs):
    """Afternoon clinics for each department's consultant, open for new bookings."""
    facility = base.facilities[fi]
    weekdays = [
        {"day_of_week": day, "start_time": "14:00:00", "end_time": "17:00:00"}
        for day in range(6)
    ]
    for team_name, consultant in base.specialists[fi].items():
        key = f"{fi}-{team_name.lower().replace(' ', '-')}"
        team = base.departments[fi][team_name]
        resource = base.put(
            "emr.SchedulableResource",
            f"consultant-resource-{key}",
            facility=facility,
            resource_type="practitioner",
            user=consultant,
        )
        schedule = base.put(
            "emr.Schedule",
            f"consultant-schedule-{key}",
            name=f"{team_name} clinic · afternoon sessions",
            resource=resource,
            valid_from=base.at - timedelta(days=42),
            valid_to=base.at + timedelta(days=60),
            organizations=[team.pk],
            care_team=[_care_team_member(consultant)],
            encounter_type="amb",
            is_public=True,
            charge_item_definition=tariffs[
                "outpatient-consultation"
                if team_name == "General Medicine"
                else "specialty-review"
            ],
            revisit_allowed_days=14,
            revisit_charge_item_definition=tariffs["follow-up"],
        )
        base.put(
            "emr.Availability",
            f"consultant-availability-{key}",
            schedule=schedule,
            name="Afternoon appointments",
            slot_type="appointment",
            slot_size_in_minutes=20,
            tokens_per_slot=1,
            create_tokens=True,
            availability=weekdays,
        )


def _opening_lots(base):
    """Identify the old four rows through their facility, public slugs and recorded lot."""
    primary = base.anchors["facilities"][0]
    opening = {}
    for item in INVENTORY_ITEMS:
        if not item.get("stock_quantity"):
            continue
        charge_slug = ChargeItemDefinition.calculate_slug_from_facility(
            primary.external_id, slugify(item["charge_item_definition"]["title"])
        )
        knowledge_slug = ProductKnowledge.calculate_slug_from_instance(
            item["product_knowledge"]["slug_value"]
        )
        matches = Product.objects.select_related(
            "product_knowledge", "charge_item_definition"
        ).filter(
            facility=primary,
            batch__lot_number=item["product_extras"]["batch"]["lot_number"],
            charge_item_definition__facility=primary,
            charge_item_definition__slug=charge_slug,
            product_knowledge__facility__isnull=True,
            product_knowledge__slug=knowledge_slug,
        )
        # A second receipt may create another product with the same lot details.
        original = matches.order_by("pk").first()
        if original is not None:
            opening[item["key"]] = original
    return opening


def _category(base, facility, title, resource):
    slug = ResourceCategory.calculate_slug_from_facility(
        facility.external_id, slugify(f"{title}-{resource}")
    )
    category, _ = ResourceCategory.objects.get_or_create(
        facility=facility,
        resource_type=resource,
        slug=slug,
        defaults={
            "title": title,
            "resource_sub_type": "other",
            "created_by": base.staff[0],
        },
    )
    return category


def _update_opening(record, fields):
    for field, value in fields.items():
        setattr(record, field, value)
    update_fields = list(fields)
    if isinstance(record, ProductKnowledge):
        update_fields.append("names_cache")
    record.save(update_fields=update_fields)


def _catalogue(base, fi, tag_configs):
    facility = base.facilities[fi]
    opening = _opening_lots(base)
    categories = {
        (title, resource): _category(base, facility, title, resource)
        for title in {item["category"] for item in INVENTORY_ITEMS}
        for resource in ("product_knowledge", "charge_item_definition")
    }
    for item in INVENTORY_ITEMS:
        key = item["key"]
        original = opening.get(key)
        product_data = item["product_knowledge"].copy()
        product_data.pop("slug_value")
        charge_data = {
            **item["charge_item_definition"],
            "category": categories[item["category"], "charge_item_definition"],
        }
        if original:
            knowledge = original.product_knowledge
            if fi == 0:
                _update_opening(knowledge, product_data)
        else:
            knowledge = base.put(
                "emr.ProductKnowledge",
                f"product-knowledge-{fi}-{key}",
                facility=facility,
                slug=ProductKnowledge.calculate_slug_from_facility(
                    facility.external_id, f"demo-{key}"
                ),
                status="active",
                category=categories[item["category"], "product_knowledge"],
                tags=[tag.pk for tag in tag_configs]
                if product_data["product_type"] == "medication"
                else [tag_configs[0].pk],
                **product_data,
            )
        if original and fi == 0:
            definition = original.charge_item_definition
            # Keep the adopted hospital tariff when enriching its catalogue entry.
            charge_data.pop("price_components")
            _update_opening(definition, charge_data)
        else:
            definition = base.put(
                "emr.ChargeItemDefinition",
                f"stock-price-{fi}-{key}",
                facility=facility,
                slug=ChargeItemDefinition.calculate_slug_from_facility(
                    facility.external_id, f"demo-stock-{key}"
                ),
                status="active",
                **charge_data,
            )
        yield item, knowledge, definition, original if fi == 0 else None


def _stock_suppliers(base, fi):
    # Only adopt suppliers already attached to the original fixture's opening orders.
    receipts = (
        DeliveryOrder.objects.filter(
            destination=base.anchors["locations"]["Pharmacy"],
            supplier__isnull=False,
            name__startswith="Initial Stock Delivery",
        )
        .select_related("supplier")
        .order_by("pk")
    )
    suppliers = list({o.supplier_id: o.supplier for o in receipts}.values())
    if fi or not suppliers:
        suppliers.append(
            base.put(
                "emr.Organization",
                f"supplier-{fi}",
                name=(
                    "Cedarline Supplies",
                    "Riverbend Distribution",
                    "Linden Medical Supply",
                )[fi],
                description="Licensed distributor of pharmacy and ward stock for the district.",
                org_type="product_supplier",
            )
        )
    return suppliers


def _stock_product(base, fi, item, lot, knowledge, definition, opening, expiry):
    # Each lot keeps its external ID and printed batch number on upgrade.
    facility = base.facilities[fi]
    values = item["product_extras"]
    fields = {
        "standard_pack_size": values["standard_pack_size"],
        "purchase_price": Decimal(values["purchase_price"]),
        "product_type": knowledge.product_type,
        "expiration_date": expiry,
    }
    if opening and lot == 0:
        _update_opening(opening, fields)
        return opening
    return base.put(
        "emr.Product",
        f"product-{fi}-{item['key']}-{lot}",
        facility=facility,
        status="active",
        product_knowledge=knowledge,
        charge_item_definition=definition,
        initial_fields={
            "batch": {
                "lot_number": f"{knowledge.alternate_identifier}-{fi + 1}{lot + 1}-{base.at.year % 100:02d}"
            }
        },
        **fields,
    )


def _stock_inventory(base, key, location, product):
    existing = InventoryItem.objects.filter(location=location, product=product).first()
    if existing and existing.external_id != stable_id("emr.InventoryItem", key):
        return existing
    return base.put(
        "emr.InventoryItem", key, location=location, product=product, status="active"
    )


def _transfer_packs(pack_size, demand):
    # Every transfer is a whole outer pack. Keep three packs on the pharmacy
    # shelf, or enough for every prescription written at this site.
    minimum = max(3 * pack_size, demand + pack_size)
    return (minimum + pack_size - 1) // pack_size


def load_stock_movements(base, fi):
    facility = base.facilities[fi]
    stores, pharmacy = base.locations[fi][4], base.locations[fi][3]
    tag_configs = []
    for tag, category in (("Essential stock", "admin"), ("Pharmacy review", "drug")):
        tag_configs.append(
            base.put(
                "emr.TagConfig",
                f"product-tag-{fi}-{category}",
                facility=facility,
                resource="product_knowledge",
                display=tag,
                status="active",
                category=category,
            )
        )
    suppliers = _stock_suppliers(base, fi)
    site_visits = [
        (encounter, condition)
        for encounter, condition in zip(base.encounters, base.conditions, strict=True)
        if encounter.facility_id == facility.pk
    ]
    starts = [
        base.at,
        *(datetime.fromisoformat(enc.period["start"]) for enc, _ in site_visits),
    ]
    # Historical stock visits retain their real dates even when a different demo
    # day is requested. Their generated follow-ups can reach another month back.
    first_receipt = min(
        base.at - timedelta(days=160),
        min(starts) - timedelta(days=len(INVENTORY_ITEMS) + 40),
    )
    last_visit = max(starts)
    # A course can be dispensed at the current visit and its earlier follow-up.
    # Charts with two long-term medicines also draw on the second stock line.
    demand = Counter()
    for _, condition in site_visits:
        course = THERAPY_BY_CONDITION.get(condition.code["code"])
        if course:
            demand[course.stock] += 2 * units_supplied(course)
    combined = demand["amlodipine"] + demand["metformin"]
    demand["amlodipine"] = demand["metformin"] = combined
    if not hasattr(base, "pharmacy_stock"):
        base.pharmacy_stock = {}
    base.pharmacy_stock[fi] = {}
    for j, (item, knowledge, definition, opening) in enumerate(
        _catalogue(base, fi, tag_configs)
    ):
        slug = item["key"]
        name = knowledge.name
        for lot in range(2):
            key = f"{fi}-{slug}-{lot}"
            product = _stock_product(
                base,
                fi,
                item,
                lot,
                knowledge,
                definition,
                opening,
                last_visit
                + timedelta(
                    days=min(
                        65 + lot * 180 + j * 6, (date.max - last_visit.date()).days
                    )
                ),
            )
            store_item = _stock_inventory(base, f"store-item-{key}", stores, product)
            pharmacy_item = _stock_inventory(
                base, f"pharmacy-item-{key}", pharmacy, product
            )
            if lot == 0:
                base.pharmacy_stock[fi][slug] = pharmacy_item
            pack_size = product.standard_pack_size
            transfer_packs = _transfer_packs(pack_size, demand[slug])
            transfer = transfer_packs * pack_size
            received_packs = transfer_packs + 3 + (j + lot) % 5
            received = received_packs * pack_size
            supplier = suppliers[(j + lot) % len(suppliers)]
            receive_order = base.put(
                "emr.DeliveryOrder",
                f"receipt-{key}",
                name=f"Goods receipt · {name} · {product.batch['lot_number']}",
                note=f"{item['pack_label']}. Manufacturer: {item['manufacturer']}. Batch and expiry checked on receipt.",
                status="completed",
                supplier=supplier,
                origin=None,
                destination=stores,
            )
            # Leave enough time to receive and transfer every second lot before clinic day.
            when = (
                first_receipt
                if lot == 0
                else base.at - timedelta(days=len(INVENTORY_ITEMS) + 3)
            ) + timedelta(days=j)
            base.stamp(receive_order, when)
            receipt = base.put(
                "emr.SupplyDelivery",
                f"receipt-line-{key}",
                status="completed",
                supplied_item=product,
                supplied_inventory_item=store_item,
                order=receive_order,
                supplied_item_condition="normal",
                delivery_type="product",
                supplied_item_quantity=received,
                supplied_item_pack_quantity=received_packs,
                supplied_item_pack_size=pack_size,
                # The purchase price is per base unit and TPR is per pack in CARE.
                total_purchase_price=product.purchase_price * pack_size,
            )
            base.stamp(receipt, when + timedelta(minutes=20))
            in_transit = lot == 1 and j % 3 == 0
            status = "in_progress" if in_transit else "completed"
            requested_at = (
                base.at - timedelta(hours=3) if in_transit else when + timedelta(days=2)
            )
            request_order = base.put(
                "emr.RequestOrder",
                f"request-order-{key}",
                name=f"Restock {name} · {product.batch['lot_number']}",
                status=status,
                origin=stores,
                destination=pharmacy,
                priority="urgent" if in_transit else "routine",
                intent="order",
                category="central",
                reason="ward_stock",
            )
            base.stamp(request_order, requested_at)
            request = base.put(
                "emr.SupplyRequest",
                f"request-line-{key}",
                item=knowledge,
                order=request_order,
                status="active" if in_transit else "completed",
                quantity=transfer,
                supplied_item_condition="normal",
            )
            base.stamp(request, requested_at)
            transfer_order = base.put(
                "emr.DeliveryOrder",
                f"transfer-{key}",
                name=f"Stores to pharmacy · {name}",
                status=status,
                origin=stores,
                destination=pharmacy,
            )
            base.stamp(transfer_order, requested_at + timedelta(hours=1))
            line = base.put(
                "emr.SupplyDelivery",
                f"transfer-line-{key}",
                order=transfer_order,
                supply_request=request,
                supplied_item=None,
                supplied_inventory_item=store_item,
                status=status,
                delivery_type="product",
                supplied_item_condition="normal",
                supplied_item_quantity=transfer,
                supplied_item_pack_quantity=transfer_packs,
                supplied_item_pack_size=pack_size,
            )
            base.stamp(line, requested_at + timedelta(hours=1))
            sync_inventory_item(inventory_item=store_item)
            sync_inventory_item(inventory_item=pharmacy_item)


def medication_for_facility(facility, key):
    """Return the medicine definition carried by this facility's priced stock."""
    item = next(item for item in INVENTORY_ITEMS if item["key"] == key)
    return (
        Product.objects.filter(
            facility=facility,
            product_knowledge__alternate_identifier=item["product_knowledge"][
                "alternate_identifier"
            ],
            charge_item_definition__facility=facility,
        )
        .select_related("product_knowledge")
        .earliest("pk")
        .product_knowledge
    )


def paracetamol_for_facility(facility):
    return medication_for_facility(facility, "paracetamol")

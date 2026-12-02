"""Appointment, stock and dispensing scenarios for the shared fixture cohort."""

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.inventory_item import InventoryItem
from care.emr.models.product import Product
from care.emr.models.product_knowledge import ProductKnowledge
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.scheduling.schedule import Schedule
from care.emr.models.supply_delivery import DeliveryOrder
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.fixtures.base import slugify
from care.fixtures.casebook import THERAPY_BY_CONDITION, units_supplied
from care.fixtures.constants import INVENTORY_ITEMS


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


def load_clinic_sessions(base, fi):
    """Schedule location clinics around the real visits at each facility."""
    facility = base.facilities[fi]
    doctor = base.staff[1 + fi * 6]
    tariffs = base.visit_tariffs[facility.pk]
    questionnaire = base.visit_questionnaires.get(facility.pk)
    questionnaire_id = str(questionnaire.external_id) if questionnaire else None
    # Admitted patients are on the wards, not in the outpatient appointment book.
    site_visits = [
        i
        for i, encounter in enumerate(base.encounters)
        if encounter.facility_id == facility.pk and not base.stays[i]
    ]
    if fi == 0:
        # The original fixture booked patients into this practitioner's schedule.
        # Add the new defaults directly, preserving bookings, slots and its identity.
        original = Schedule.objects.filter(
            resource__facility=facility,
            resource__user=base.anchors["users"]["Doctor"],
            name="Doctor Consultation Schedule",
        )
        original.update(
            encounter_type="amb",
            organizations=[base.teams[fi][0].pk],
            questionnaire_id=questionnaire_id,
            charge_item_definition=tariffs[0],
            care_team=[_care_team_member(doctor)],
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
    for clinic in range(2):
        key = f"{fi}-{clinic}"
        title = ("Outpatient clinic", "Specialty review")[clinic]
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
            care_team=[_care_team_member(doctor)],
            encounter_type="amb",
            is_public=clinic == 0,
            charge_item_definition=tariffs[clinic],
            revisit_allowed_days=14,
            revisit_charge_item_definition=tariffs[3],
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
            current_token=None,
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
        partition = site_visits[clinic::2]
        # Two preceding days and the following day provide useful calendar navigation.
        for day_offset in (-2, -1, 0, 1):
            booked_slots = 12 if day_offset <= 0 else 6
            for slot_index in range(16):
                start = (base.at + timedelta(days=day_offset)).replace(
                    hour=8, minute=0
                ) + timedelta(minutes=slot_index * 15)
                slot_key = f"{key}-{day_offset}-{slot_index}"
                has_booking = bool(partition) and slot_index < booked_slots
                slot = base.put(
                    "emr.TokenSlot",
                    f"slot-{slot_key}",
                    resource=resource,
                    availability=availability,
                    start_datetime=start,
                    end_datetime=start + timedelta(minutes=15),
                    allocated=int(has_booking),
                )
                if not has_booking:
                    continue
                i = partition[
                    (slot_index + {0: 0, -1: 12, -2: 24, 1: 36}[day_offset])
                    % len(partition)
                ]
                if day_offset < 0:
                    status = "noshow" if slot_index == booked_slots - 1 else "fulfilled"
                elif day_offset > 0:
                    status = "booked"
                else:
                    status = (
                        ["fulfilled"] * 3
                        + ["in_consultation", "checked_in", "arrived"]
                        + ["booked"] * 6
                    )[slot_index]
                booking = base.put(
                    "emr.TokenBooking",
                    f"booking-{slot_key}",
                    token_slot=slot,
                    patient=base.patients[i],
                    booked_by=doctor,
                    status=status,
                    note=base.conditions[i].note,
                    token=None,
                    associated_encounter=None,
                )
                booked_at = start - timedelta(days=2, minutes=5 + slot_index)
                base.stamp(booking, booked_at)
                type(booking).objects.filter(pk=booking.pk).update(booked_on=booked_at)
                if day_offset == 0 and status in ("fulfilled", "in_consultation"):
                    _todays_visit(base, fi, clinic, slot_key, i, booking, start, doctor)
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
                        type(service_point).objects.filter(pk=service_point.pk).update(
                            current_token=token
                        )


def _todays_visit(base, fi, clinic, slot_key, i, booking, start, doctor):
    """Open the consultation for a patient seen from today's appointment list."""
    patient, case, nurse = base.patients[i], base.cases[i], base.staff[2 + fi * 6]
    done = booking.status == "fulfilled"
    end = start + timedelta(minutes=18)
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
        external_identifier=f"OPD-{fi + 1}{clinic}-{start:%H%M}",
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
    readings = (
        (
            "8867-4",
            "Heart rate",
            68 + (i * 5) % 22 + case.pulse // 2,
            "/min",
            "beats/min",
        ),
        ("8480-6", "Systolic blood pressure", 114 + i % 27, "mm[Hg]", "mmHg"),
        ("8462-4", "Diastolic blood pressure", 70 + i % 15, "mm[Hg]", "mmHg"),
        ("8310-5", "Body temperature", round(36.6 + (i % 5) / 10, 1), "Cel", "°C"),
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
        clinical_status="active",
        verification_status="confirmed",
        category="chronic_condition" if case.chronic else "encounter_diagnosis",
        severity=case.severity,
        onset=base.conditions[i].onset,
        recorded_date=start + timedelta(minutes=8),
        code=base.conditions[i].code,
        body_site=base.conditions[i].body_site,
        note=f"Follow-up appointment. {case.note}",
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
        team = next(
            (
                member.organization
                for member in consultant.facilityorganizationuser_set.filter(
                    organization__facility=facility
                )
            ),
            None,
        )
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
            organizations=[team.pk] if team else [],
            care_team=[_care_team_member(consultant)],
            encounter_type="amb",
            is_public=True,
            charge_item_definition=tariffs[1],
            revisit_allowed_days=14,
            revisit_charge_item_definition=tariffs[3],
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
        if matches.exists():
            opening[item["key"]] = matches.get()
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
    first_receipt = min(base.at - timedelta(days=160), min(starts) - timedelta(days=60))
    last_visit = max(starts)
    # A course can be dispensed at the current visit and its earlier follow-up.
    # Charts with two long-term medicines also draw on the second stock line.
    demand = Counter()
    for _, condition in site_visits:
        course = THERAPY_BY_CONDITION.get(condition.code["code"])
        if course:
            demand[course.stock] += 2 * units_supplied(course)
    demand["amlodipine"] += demand["metformin"]
    demand["metformin"] += demand["amlodipine"]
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
                last_visit + timedelta(days=65 + lot * 180 + j * 6),
            )
            store_item = InventoryItem.objects.filter(
                location=stores, product=product
            ).first() or base.put(
                "emr.InventoryItem",
                f"store-item-{key}",
                location=stores,
                product=product,
                status="active",
            )
            pharmacy_item = InventoryItem.objects.filter(
                location=pharmacy, product=product
            ).first() or base.put(
                "emr.InventoryItem",
                f"pharmacy-item-{key}",
                location=pharmacy,
                product=product,
                status="active",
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
            when = (
                first_receipt if lot == 0 else base.at - timedelta(days=28)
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

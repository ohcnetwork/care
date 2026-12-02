"""Appointment, stock and dispensing scenarios for the shared fixture cohort."""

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
    site_visits = [
        i
        for i, encounter in enumerate(base.encounters)
        if encounter.facility_id == facility.pk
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


def _transfer_packs(slug, unit, pack_size, visits, chronic_reviews):
    # Tablets/capsules move in strips. Bottles, inhalers and ward supplies
    # turn over in smaller volumes; every transfer is a whole outer pack.
    if slug in {"amlodipine", "metformin"}:
        # A 30-tablet refill can be dispensed both at the current review
        # and on its historical visit; some charts carry both medicines.
        demand = chronic_reviews * 60
    elif unit in {"{tbl}", "{capsule}"}:
        demand = visits * 18
    else:
        demand = visits * 2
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
    chronic_reviews = sum(
        condition.code["code"] in {"38341003", "44054006"}
        for _, condition in site_visits
    )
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
            transfer_packs = _transfer_packs(
                slug,
                knowledge.base_unit["code"],
                pack_size,
                len(site_visits),
                chronic_reviews,
            )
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

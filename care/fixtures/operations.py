"""Appointment, stock and dispensing scenarios for the shared fixture cohort."""

from datetime import datetime, timedelta
from decimal import Decimal

from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.inventory_item import InventoryItem
from care.emr.models.product import Product
from care.emr.models.product_knowledge import ProductKnowledge
from care.emr.models.scheduling.schedule import Schedule
from care.emr.models.supply_delivery import DeliveryOrder
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.fixtures.constants import INVENTORY_ITEMS, build_price_components

CATALOG = (
    ("ors", "Oral rehydration salts sachet", "medication", "{sachet}", "sachet", 12),
    ("paracetamol", "Paracetamol 500 mg tablet", "medication", "{tbl}", "tablet", 2),
    ("saline", "Saline nasal spray", "medication", "{bottle}", "bottle", 38),
    ("adhesive", "Hypoallergenic adhesive tape", "consumable", "{roll}", "roll", 28),
    ("dressings", "Sterile gauze dressing pack", "consumable", "{pack}", "pack", 14),
    ("gloves", "Examination gloves, medium", "consumable", "{pair}", "pair", 8),
    ("sample-cup", "Sterile specimen container", "consumable", "{each}", "each", 6),
    (
        "nutrition",
        "Nutrition supplement sachet",
        "nutritional_product",
        "{sachet}",
        "sachet",
        32,
    ),
    ("amoxicillin", "Amoxicillin", "medication", "{tbl}", "tablet", 30),
    ("ibuprofen", "Ibuprofen", "medication", "{tbl}", "tablet", 18),
)


def _care_team_member(doctor):
    return {
        "user_id": doctor.pk,
        "role": {
            "system": "http://snomed.info/sct",
            "code": "158965000",
            "display": "Medical practitioner",
        },
    }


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
                    note="Scheduled outpatient review.",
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


def _catalogue(base, fi, tag_configs):
    facility = base.facilities[fi]
    stock_templates = {
        item["product_knowledge"]["name"].lower(): item for item in INVENTORY_ITEMS
    }
    for j, (slug, name, kind, code, unit, price) in enumerate(CATALOG):
        stock_template = stock_templates.get(slug)
        title = (
            stock_template["charge_item_definition"]["title"]
            if stock_template
            else name
        )
        definition = (
            ChargeItemDefinition.objects.filter(facility=facility, title=title)
            .order_by("pk")
            .first()
        )
        if definition is None:
            components = (
                stock_template["charge_item_definition"]["price_components"]
                if stock_template
                else build_price_components(price)
            )
            definition = base.put(
                "emr.ChargeItemDefinition",
                f"stock-price-{fi}-{slug}",
                facility=facility,
                slug=f"f-{facility.external_id}-demo-stock-{slug}",
                title=title,
                status="active",
                price_components=components,
            )
        # Stock knowledge for the original catalogue is instance-wide; several
        # facilities can price and receive those same products independently.
        shared = None
        if stock_template:
            shared = (
                ProductKnowledge.objects.filter(
                    facility__isnull=True,
                    name=stock_template["product_knowledge"]["name"],
                )
                .order_by("pk")
                .first()
            )
        knowledge = shared or base.put(
            "emr.ProductKnowledge",
            f"product-knowledge-{fi}-{slug}",
            facility=facility,
            slug=f"f-{facility.external_id}-demo-{slug}",
            alternate_identifier=f"DEMO-{fi + 1}-{j + 101}",
            status="active",
            product_type=kind,
            name=name,
            names=[{"name_type": "alias", "name": slug.replace("-", " ")}],
            definitional=None,
            code=None,
            base_unit={
                "system": "http://unitsofmeasure.org",
                "code": code,
                "display": unit,
            },
            tags=[tag_configs[0].pk, tag_configs[1].pk]
            if kind == "medication"
            else [tag_configs[0].pk],
        )
        yield j, slug, name, kind, price, stock_template, knowledge, definition


def _dispense_visits(base, fi, catalog):
    facility = base.facilities[fi]
    pharmacy = base.locations[fi][3]
    site_visits = (
        i
        for i, encounter in enumerate(base.encounters)
        if encounter.facility_id == facility.pk
    )
    for n, i in enumerate(site_visits):
        if n % 2:
            continue
        status = ("completed", "in_progress", "draft")[n // 2 % 3]
        order = base.put(
            "emr.DispenseOrder",
            f"dispense-order-{i}",
            name=f"Pharmacy collection · {base.patients[i].name}",
            status=status,
            location=pharmacy,
            facility=facility,
            patient=base.patients[i],
            alternate_identifier=f"DEMO-RX-{i + 1001}",
        )
        # Use a current collection window after the opening receipts and transfers.
        at = (
            base.at - timedelta(days=1 + n % 8)
            if status == "completed"
            else base.at - timedelta(minutes=n + 10)
        )
        visit_start = datetime.fromisoformat(base.encounters[i].period["start"])
        at = max(at, visit_start + timedelta(minutes=26))
        base.stamp(order, at)
        medication = catalog[n // 2 % 3]
        quantity = 1 + n % 3
        dispense = base.put(
            "emr.MedicationDispense",
            f"dispense-{i}",
            status={
                "completed": "completed",
                "in_progress": "in_progress",
                "draft": "preparation",
            }[status],
            category="outpatient",
            when_prepared=at,
            when_handed_over=at + timedelta(minutes=10)
            if status == "completed"
            else None,
            encounter=base.encounters[i],
            patient=base.patients[i],
            location=pharmacy,
            item=medication,
            order=order,
            quantity=quantity,
            dosage_instruction=[],
            substitution=None,
            note="Synthetic outpatient collection.",
        )
        base.stamp(dispense, at)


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
    supplier = (
        DeliveryOrder.objects.filter(destination=pharmacy, supplier__isnull=False)
        .select_related("supplier")
        .order_by("pk")
        .first()
    )
    supplier = (
        supplier.supplier
        if supplier
        else base.put(
            "emr.Organization",
            f"supplier-{fi}",
            name=(
                "Cedarline Supplies",
                "Riverbend Distribution",
                "Linden Medical Supply",
            )[fi],
            description="Fictional distributor for the synthetic demo campus.",
            org_type="product_supplier",
        )
    )
    catalog = []
    inventories = []
    for j, slug, name, kind, price, stock_template, knowledge, definition in _catalogue(
        base, fi, tag_configs
    ):
        preferred = None
        for lot in range(2):
            key = f"{fi}-{slug}-{lot}"
            original = None
            if fi == 0 and stock_template and lot == 0:
                original = (
                    Product.objects.filter(
                        facility=facility,
                        product_knowledge=knowledge,
                        batch__lot_number=stock_template["product_extras"]["batch"][
                            "lot_number"
                        ],
                    )
                    .order_by("pk")
                    .first()
                )
            product = original or base.put(
                "emr.Product",
                f"product-{key}",
                facility=facility,
                status="active",
                product_type=kind,
                product_knowledge=knowledge,
                charge_item_definition=definition,
                batch={"lot_number": f"DEMO-{fi + 1}{j + 1:02d}-{lot + 1:02d}"},
                expiration_date=base.at + timedelta(days=65 + lot * 180 + j * 9),
                standard_pack_size=10,
                purchase_price=Decimal(price),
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
            inventories.extend((store_item, pharmacy_item))
            if lot == 0:
                preferred = pharmacy_item
            pack_size = product.standard_pack_size or 1
            received = (180 + 20 * j) * (lot + 1)
            received = ((received + pack_size - 1) // pack_size) * pack_size
            transfer = 60 + j * 10 + (len(base.patients) // 144) * 20
            receive_order = base.put(
                "emr.DeliveryOrder",
                f"receipt-{key}",
                name=f"Inbound {slug} · lot {lot + 1}",
                status="completed",
                supplier=supplier,
                origin=None,
                destination=stores,
            )
            when = base.at - timedelta(days=35 - j - lot)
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
                supplied_item_pack_quantity=received // pack_size,
                supplied_item_pack_size=pack_size,
                total_purchase_price=received * price,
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
                name=f"Restock {name} · lot {lot + 1}",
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
                supplied_item_pack_quantity=None,
                supplied_item_pack_size=None,
            )
            base.stamp(line, requested_at + timedelta(hours=1))
        catalog.append(preferred)
    _dispense_visits(base, fi, catalog)
    for item in inventories:
        sync_inventory_item(inventory_item=item)
        if item.net_content < 0:
            msg = f"Insufficient synthetic inventory for {item.product.batch['lot_number']}"
            raise ValueError(msg)


def paracetamol_for_facility(facility):
    """Resolve the same medicine that has priced lots in this facility."""
    return (
        Product.objects.filter(
            facility=facility, charge_item_definition__title="Paracetamol 500mg Tablet"
        )
        .select_related("product_knowledge")
        .order_by("pk")[0]
        .product_knowledge
    )

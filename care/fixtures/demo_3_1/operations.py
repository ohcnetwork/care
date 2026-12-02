"""Operational records for the Care 3.1 synthetic demo campus."""

from datetime import datetime, timedelta
from decimal import Decimal

from care.emr.resources.account.sync_items import sync_account_items
from care.emr.resources.charge_item.sync_charge_item_costs import sync_charge_item_costs
from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
    sync_inventory_item,
)
from care.emr.resources.invoice.sync_items import sync_invoice_items

# Synthetic local tariffs in INR. The GST example demonstrates a configured zero rate.
GST = {
    "system": "http://ohc.network/codes/monetary/tax",
    "code": "gst",
    "display": "GST",
}
TARIFFS = (
    ("outpatient-consultation", "Outpatient consultation", 550),
    ("specialty-review", "Specialist review", 850),
    ("sample-processing", "Sample collection and processing", 175),
    ("follow-up", "Follow-up consultation", 300),
)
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
)


def timestamp(ctx, row, at):
    ctx.stamp(row, at)
    return row


def tariffs(ctx, fi):
    facility = ctx.facilities[fi]
    definitions = []
    for slug, title, amount in TARIFFS:
        definitions.append(
            ctx.put(
                "emr.ChargeItemDefinition",
                f"tariff-{fi}-{slug}",
                facility=facility,
                slug=f"f-{facility.external_id}-demo-{slug}",
                title=title,
                status="active",
                price_components=[
                    {"monetary_component_type": "base", "amount": str(amount)},
                    {"monetary_component_type": "tax", "factor": "0", "code": GST},
                ],
            )
        )
    return definitions


def seed_finance(ctx, fi, definitions):
    facility = ctx.facilities[fi]
    for i in range(fi, len(ctx.patients), len(ctx.facilities)):
        patient, encounter = ctx.patients[i], ctx.encounters[i]
        start = datetime.fromisoformat(encounter.period["start"])
        account_state = i // len(ctx.facilities) % 5
        # Five common states: a partially paid invoice, paid/closed, draft, issued, and accrued charges.
        invoice_status = ("issued", "balanced", "draft", "issued", None)[account_state]
        closed = account_state == 1
        account = ctx.put(
            "emr.Account",
            f"account-{i}",
            facility=facility,
            patient=patient,
            primary_encounter=encounter,
            name=f"Outpatient account · {patient.name}",
            status="inactive" if closed else "active",
            billing_status="closed_completed"
            if closed
            else ("billing" if invoice_status else "open"),
            service_period={
                "start": start.isoformat(),
                **({"end": (start + timedelta(hours=2)).isoformat()} if closed else {}),
            },
            cached_items=[],
            calculated_at=start,
        )
        timestamp(ctx, account, start)
        invoice = None
        if invoice_status:
            invoice = ctx.put(
                "emr.Invoice",
                f"invoice-{i}",
                facility=facility,
                patient=patient,
                account=account,
                number=f"D31-{fi + 1}-{i + 1001:05d}",
                title=f"Visit {i + 1001} · Outpatient services",
                status=invoice_status,
                issue_date=None
                if invoice_status == "draft"
                else start + timedelta(minutes=35),
                charge_items=[],
                total_price_components=[],
                charge_items_copy=[],
                total_net=0,
                total_gross=0,
            )
            timestamp(ctx, invoice, start + timedelta(minutes=35))
        attached = []
        for j, tariff in enumerate(
            (definitions[0 if i % 4 else 1], definitions[2], definitions[3])
        ):
            # The draft account has both attached and unattached items for the live attach action.
            assigned = (
                None
                if invoice_status == "draft" and tariff == definitions[3]
                else invoice
            )
            charge = ctx.put(
                "emr.ChargeItem",
                f"charge-{i}-{j}",
                facility=facility,
                patient=patient,
                account=account,
                encounter=encounter,
                title=tariff.title,
                charge_item_definition=tariff,
                quantity=1,
                unit_price_components=tariff.price_components,
                total_price_components=[],
                total_price=0,
                status=("paid" if closed else "billed") if assigned else "billable",
                paid_invoice=assigned,
                paid_on=start + timedelta(hours=1) if closed else None,
            )
            sync_charge_item_costs(charge)
            charge.save(update_fields=["total_price", "total_price_components"])
            timestamp(ctx, charge, start + timedelta(minutes=10 + j * 5))
            if assigned:
                attached.append(charge.pk)
        if invoice:
            invoice.charge_items = attached
            sync_invoice_items(invoice)
            invoice.save(
                update_fields=[
                    "charge_items",
                    "total_price_components",
                    "charge_items_copy",
                    "total_net",
                    "total_gross",
                ]
            )
            if account_state in (0, 1):
                amount = (
                    invoice.total_gross
                    if closed
                    else (invoice.total_gross / 2).quantize(Decimal("0.01"))
                )
                payment = ctx.put(
                    "emr.PaymentReconciliation",
                    f"payment-{i}",
                    facility=facility,
                    target_invoice=invoice,
                    account=account,
                    reconciliation_type="payment",
                    status="active",
                    kind="deposit",
                    issuer_type="patient",
                    outcome="complete",
                    tendered_amount=amount,
                    returned_amount=0,
                    amount=amount,
                    reference_number=f"DEMO-RCT-{i + 1001}",
                    method="cash" if i % 2 else "debc",
                    location=ctx.locations[fi][0],
                    payment_datetime=start + timedelta(hours=1),
                )
                timestamp(ctx, payment, start + timedelta(hours=1))
        sync_account_items(account)
        account.calculated_at = start + timedelta(hours=2)
        account.save(
            update_fields=[
                "total_billable_charge_items",
                "total_gross",
                "total_paid",
                "total_balance",
                "calculated_at",
            ]
        )


def seed_scheduling(ctx, fi, definitions):
    facility = ctx.facilities[fi]
    doctor = ctx.staff[1 + fi * 6]
    category = ctx.put(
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
        resource = ctx.put(
            "emr.SchedulableResource",
            f"resource-{key}",
            facility=facility,
            resource_type="location",
            location=ctx.locations[fi][clinic],
        )
        schedule = ctx.put(
            "emr.Schedule",
            f"schedule-{key}",
            name=f"{title} · morning sessions",
            resource=resource,
            valid_from=ctx.at - timedelta(days=42),
            valid_to=ctx.at + timedelta(days=35),
            organizations=[ctx.teams[fi][clinic].pk],
            care_team=[
                {
                    "user_id": doctor.pk,
                    "role": {
                        "system": "http://snomed.info/sct",
                        "code": "158965000",
                        "display": "Medical practitioner",
                    },
                }
            ],
            encounter_type="amb",
            is_public=clinic == 0,
            charge_item_definition=definitions[clinic],
        )
        availability = ctx.put(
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
        service_point = ctx.put(
            "emr.TokenSubQueue",
            f"service-point-{key}",
            facility=facility,
            resource=resource,
            name=f"{title} desk",
            status="active",
            current_token=None,
        )
        queue = ctx.put(
            "emr.TokenQueue",
            f"queue-{key}",
            facility=facility,
            resource=resource,
            name=title,
            is_primary=True,
            date=ctx.at.date(),
        )
        partition = list(
            range(
                fi + clinic * len(ctx.facilities),
                len(ctx.patients),
                2 * len(ctx.facilities),
            )
        )
        # Two preceding days and the following day provide useful calendar navigation.
        for day_offset in (-2, -1, 0, 1):
            booked_slots = 12 if day_offset <= 0 else 6
            for slot_index in range(16):
                start = (ctx.at + timedelta(days=day_offset)).replace(
                    hour=8, minute=0
                ) + timedelta(minutes=slot_index * 15)
                slot_key = f"{key}-{day_offset}-{slot_index}"
                has_booking = bool(partition) and slot_index < booked_slots
                slot = ctx.put(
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
                booking = ctx.put(
                    "emr.TokenBooking",
                    f"booking-{slot_key}",
                    token_slot=slot,
                    patient=ctx.patients[i],
                    booked_by=doctor,
                    status=status,
                    note="Scheduled outpatient review.",
                    token=None,
                    associated_encounter=None,
                )
                booked_at = start - timedelta(days=2, minutes=5 + slot_index)
                timestamp(ctx, booking, booked_at)
                type(booking).objects.filter(pk=booking.pk).update(booked_on=booked_at)
                if day_offset == 0 and status != "booked":
                    token_status = {
                        "fulfilled": "FULFILLED",
                        "in_consultation": "IN_PROGRESS",
                    }.get(status, "CREATED")
                    token = ctx.put(
                        "emr.Token",
                        f"token-{slot_key}",
                        facility=facility,
                        patient=ctx.patients[i],
                        queue=queue,
                        category=category,
                        sub_queue=service_point,
                        booking=booking,
                        number=slot_index + 1,
                        status=token_status,
                        is_next=status == "checked_in",
                    )
                    timestamp(ctx, token, min(start - timedelta(minutes=10), ctx.at))
                    type(booking).objects.filter(pk=booking.pk).update(token=token)
                    if token_status == "IN_PROGRESS":
                        type(service_point).objects.filter(pk=service_point.pk).update(
                            current_token=token
                        )


def seed_inventory(ctx, fi):
    facility = ctx.facilities[fi]
    stores, pharmacy = ctx.locations[fi][4], ctx.locations[fi][3]
    tag_configs = []
    for tag, category in (("Essential stock", "admin"), ("Pharmacy review", "drug")):
        tag_configs.append(
            ctx.put(
                "emr.TagConfig",
                f"product-tag-{fi}-{category}",
                facility=facility,
                resource="product_knowledge",
                display=tag,
                status="active",
                category=category,
            )
        )
    supplier = ctx.put(
        "emr.Organization",
        f"supplier-{fi}",
        name=("Cedarline Supplies", "Riverbend Distribution", "Linden Medical Supply")[
            fi
        ],
        description="Fictional distributor for the synthetic demo campus.",
        org_type="product_supplier",
    )
    catalog = []
    inventories = []
    for j, (slug, name, kind, code, unit, price) in enumerate(CATALOG):
        knowledge = ctx.put(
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
        preferred = None
        for lot in range(2):
            key = f"{fi}-{slug}-{lot}"
            product = ctx.put(
                "emr.Product",
                f"product-{key}",
                facility=facility,
                status="active",
                product_type=kind,
                product_knowledge=knowledge,
                batch={"lot_number": f"DEMO-{fi + 1}{j + 1:02d}-{lot + 1:02d}"},
                expiration_date=ctx.at + timedelta(days=65 + lot * 180 + j * 9),
                standard_pack_size=10,
                purchase_price=Decimal(price),
            )
            store_item = ctx.put(
                "emr.InventoryItem",
                f"store-item-{key}",
                location=stores,
                product=product,
                status="active",
            )
            pharmacy_item = ctx.put(
                "emr.InventoryItem",
                f"pharmacy-item-{key}",
                location=pharmacy,
                product=product,
                status="active",
            )
            inventories.extend((store_item, pharmacy_item))
            if lot == 0:
                preferred = pharmacy_item
            received = (180 + 20 * j) * (lot + 1)
            transfer = 60 + j * 10 + (len(ctx.patients) // 144) * 20
            receive_order = ctx.put(
                "emr.DeliveryOrder",
                f"receipt-{key}",
                name=f"Inbound {slug} · lot {lot + 1}",
                status="completed",
                supplier=supplier,
                origin=None,
                destination=stores,
            )
            when = ctx.at - timedelta(days=35 - j - lot)
            timestamp(ctx, receive_order, when)
            receipt = ctx.put(
                "emr.SupplyDelivery",
                f"receipt-line-{key}",
                status="completed",
                supplied_item=product,
                supplied_inventory_item=store_item,
                order=receive_order,
                supplied_item_condition="normal",
                delivery_type="product",
                supplied_item_quantity=received,
                supplied_item_pack_quantity=received // 10,
                supplied_item_pack_size=10,
                total_purchase_price=received * price,
            )
            timestamp(ctx, receipt, when + timedelta(minutes=20))
            in_transit = lot == 1 and j % 3 == 0
            status = "in_progress" if in_transit else "completed"
            requested_at = (
                ctx.at - timedelta(hours=3) if in_transit else when + timedelta(days=2)
            )
            request_order = ctx.put(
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
            timestamp(ctx, request_order, requested_at)
            request = ctx.put(
                "emr.SupplyRequest",
                f"request-line-{key}",
                item=knowledge,
                order=request_order,
                status="active" if in_transit else "completed",
                quantity=transfer,
                supplied_item_condition="normal",
            )
            timestamp(ctx, request, requested_at)
            transfer_order = ctx.put(
                "emr.DeliveryOrder",
                f"transfer-{key}",
                name=f"Stores to pharmacy · {name}",
                status=status,
                origin=stores,
                destination=pharmacy,
            )
            timestamp(ctx, transfer_order, requested_at + timedelta(hours=1))
            line = ctx.put(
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
                supplied_item_pack_quantity=transfer // 10,
                supplied_item_pack_size=10,
            )
            timestamp(ctx, line, requested_at + timedelta(hours=1))
        catalog.append(preferred)
    for n, i in enumerate(range(fi, len(ctx.patients), len(ctx.facilities))):
        if n % 2:
            continue
        status = ("completed", "in_progress", "draft")[n // 2 % 3]
        order = ctx.put(
            "emr.DispenseOrder",
            f"dispense-order-{i}",
            name=f"Pharmacy collection · {ctx.patients[i].name}",
            status=status,
            location=pharmacy,
            facility=facility,
            patient=ctx.patients[i],
            alternate_identifier=f"DEMO-RX-{i + 1001}",
        )
        # Use a current collection window after the opening receipts and transfers.
        at = (
            ctx.at - timedelta(days=1 + n % 8)
            if status == "completed"
            else ctx.at - timedelta(minutes=n + 10)
        )
        timestamp(ctx, order, at)
        medication = catalog[n // 2 % 3]
        quantity = 1 + n % 3
        dispense = ctx.put(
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
            encounter=ctx.encounters[i],
            patient=ctx.patients[i],
            location=pharmacy,
            item=medication,
            order=order,
            quantity=quantity,
            dosage_instruction=[],
            substitution=None,
            note="Synthetic outpatient collection.",
        )
        timestamp(ctx, dispense, at)
    for item in inventories:
        sync_inventory_item(inventory_item=item)
        if item.net_content < 0:
            msg = f"Insufficient synthetic inventory for {item.product.batch['lot_number']}"
            raise ValueError(msg)


def seed_operations(ctx):
    for fi in range(len(ctx.facilities)):
        definitions = tariffs(ctx, fi)
        seed_finance(ctx, fi, definitions)
        seed_scheduling(ctx, fi, definitions)
        seed_inventory(ctx, fi)

from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from care.emr.models.account import Account
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.specimen import Specimen
from care.emr.resources.account.sync_items import sync_account_items
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.emr.resources.charge_item.spec import ChargeItemResourceOptions
from care.emr.resources.invoice.sync_items import sync_invoice_items
from care.fixtures.cohort import stable_id
from care.fixtures.constants import (
    AGE_DISCOUNT_RULES,
    LAB_TESTS,
    build_price_components,
)

# Number of patients (and accounts) the billing seed spreads invoices across.
BILLING_ACCOUNTS = 2

# Populates invoice numbers, e.g. "#INV-100-26", "#INV-101-26", ...
# The expression is evaluated as a Python f-string literal.
INVOICE_NUMBER_EXPRESSION = "f'#INV-{invoice_count + 100}-{current_year_yy}'"

# Invoice plan: (created_date offset in days, [(cid_title, quantity), ...], status).
# Charge items are built from existing charge item definitions (lab tests,
# medicines, consumables) so each links back to the catalogue. Dates are spread
# out so the invoice list date-range filter has data on both sides of any
# reasonable range, and every invoice status is represented (draft, issued,
# balanced, cancelled, entered_in_error).
INVOICE_PLAN = [
    (0, [("Complete Blood Count (CBC) Test", 1)], "draft"),
    (3, [("Paracetamol 500mg Tablet", 10)], "issued"),
    (7, [("Urinalysis Test", 1), ("Amoxicillin 500mg Capsule", 15)], "balanced"),
    (30, [("Lipid Panel Test", 1)], "issued"),
    (45, [("Fasting Blood Glucose Test", 1)], "cancelled"),
    (60, [("Ibuprofen 400mg Tablet", 20), ("Pair of Gloves", 2)], "balanced"),
    (75, [("Paracetamol 500mg Tablet", 5)], "entered_in_error"),
    (
        90,
        [
            ("Fasting Blood Glucose Test", 1),
            ("Complete Blood Count (CBC) Test", 1),
            ("Pair of Gloves", 5),
        ],
        "issued",
    ),
]


def load_catalogue_invoices(base, facility_id, patients, encounters=None):
    """Seed a comprehensive billing picture.

    For a couple of patients this creates:

    - an ``Account`` named ``"<FirstName> <YYYY-MM-DD>"``, tied to the patient's
      primary encounter,
    - ``ChargeItem`` line items built from existing charge item definitions
      (lab tests, medicines, consumables), performed by the seeding user,
    - ``Invoice`` records with generated numbers, spread across known
      ``created_date`` values, covering every status (draft, issued, balanced,
      cancelled, entered_in_error), and
    - ``PaymentReconciliation`` payments against the balanced invoices.

    ``created_date`` is backdated via an ORM update inside ``base.create_invoice``
    because the API stamps it to ``now`` on creation.
    """
    if len(patients) < BILLING_ACCOUNTS:
        return

    now = getattr(base, "at", None) or timezone.now()
    encounters = encounters or {}

    base.set_invoice_expression(facility_id, INVOICE_NUMBER_EXPRESSION)

    # Resolve charge item definition slugs by title (robust against slugify
    # quirks like "(CBC)" -> "cbc").
    cid_slugs = dict(
        ChargeItemDefinition.objects.filter(
            facility__external_id=facility_id
        ).values_list("title", "slug")
    )
    performer = str(base.user.external_id)

    accounts = []
    for patient in patients[:BILLING_ACCOUNTS]:
        first_name = patient.name.split()[0]
        account = base.create_account(
            facility_id,
            patient.id,
            name=f"{first_name} {now:%Y-%m-%d}",
        )
        encounter = encounters.get(patient.id)
        if encounter is not None:
            base.update_account(facility_id, account, primary_encounter=encounter.id)
        accounts.append((account, patient))

    for idx, (offset, items, status) in enumerate(INVOICE_PLAN):
        account, patient = accounts[idx % len(accounts)]
        # Only invoice items created by this apply call. Cancelled/error
        # invoices return older items to billable status on the same account.
        before = {ci.id for ci in base.list_charge_items(facility_id, account.id)}
        requests = [
            {
                "quantity": str(quantity),
                "charge_item_definition": cid_slugs[title],
                "patient": patient.id,
                "account": account.id,
                "performer_actor": performer,
            }
            for title, quantity in items
        ]
        base.apply_charge_item_defs(facility_id, requests)
        charge_item_ids = [
            charge_item.id
            for charge_item in base.list_charge_items(facility_id, account.id)
            if charge_item.id not in before
        ]
        created = now - timedelta(days=offset)
        invoice = base.create_invoice(
            facility_id,
            account.id,
            charge_item_ids,
            created_date=created,
        )

        if status == "draft":
            continue
        if status == "entered_in_error":
            base.cancel_invoice(facility_id, invoice, reason="entered_in_error")
            continue

        invoice = base.issue_invoice(
            facility_id, invoice, issue_date=created.isoformat()
        )
        if status == "issued":
            continue
        if status == "cancelled":
            base.cancel_invoice(facility_id, invoice, reason="cancelled")
            continue
        if status == "balanced":
            base.create_payment_reconciliation(
                facility_id,
                account.id,
                tendered_amount=str(invoice.total_gross),
                returned_amount=0,
                target_invoice=invoice.id,
                payment_datetime=created.isoformat(),
            )
            base.balance_invoice(facility_id, invoice)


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


def _visit_tariffs(base, fi):
    facility = base.facilities[fi]
    definitions = []
    for slug, title, amount in TARIFFS:
        definitions.append(
            base.put(
                "emr.ChargeItemDefinition",
                f"tariff-{fi}-{slug}",
                facility=facility,
                slug=f"f-{facility.external_id}-demo-{slug}",
                title=title,
                status="active",
                price_components=build_price_components(
                    amount,
                    extra=[
                        {"monetary_component_type": "tax", "factor": "0", "code": GST}
                    ],
                ),
            )
        )
    return definitions


def _charge(
    base,
    key,
    definition,
    order,
    account,
    when,
    *,
    invoice=None,
    paid_at=None,
    status="billable",
    resource_type=None,
    quantity=1,
    reverse=False,
    performer=None,
    note="",
):
    # The same evaluator used by service-request creation applies catalogue discounts
    # and the facility's monetary configuration before totals are copied onto a bill.
    calculated = apply_charge_item_definition(
        deepcopy(definition) if reverse else definition,
        order.patient,
        account.facility,
        encounter=order.encounter,
        account=account,
        quantity=quantity,
        reverse=reverse,
    )
    charge = base.put(
        "emr.ChargeItem",
        key,
        facility=account.facility,
        encounter=order.encounter,
        patient=order.patient,
        account=account,
        charge_item_definition=definition,
        title=calculated.title,
        description=calculated.description,
        quantity=calculated.quantity,
        discount_configuration=calculated.discount_configuration,
        unit_price_components=calculated.unit_price_components,
        total_price_components=calculated.total_price_components,
        total_price=calculated.total_price,
        service_resource=resource_type,
        service_resource_id=str(order.external_id) if resource_type else None,
        performer_actor=performer or getattr(order, "requester", None),
        note=note,
        paid_invoice=invoice,
        paid_on=paid_at,
        status=("paid" if paid_at else "billed") if invoice else status,
    )
    base.stamp(charge, when)
    return charge


def _lab_charges(base, index, order, account, *, invoice=None, paid_at=None):
    charges = []
    for position, definition in enumerate(
        ChargeItemDefinition.objects.filter(
            pk__in=order.activity_definition.charge_item_definitions,
            facility=order.facility,
        ).order_by("pk")
    ):
        key = (
            f"charge-{index}-1"
            if position == 0
            else f"charge-{index}-lab-{definition.external_id}"
        )
        charges.append(
            _charge(
                base,
                key,
                definition,
                order,
                account,
                order.created_date,
                resource_type=ChargeItemResourceOptions.service_request.value,
                invoice=invoice,
                paid_at=paid_at,
            )
        )
    return charges


def _load_patient_accounts(base, fi, definitions, billed_visits):
    facility = base.facilities[fi]
    for i, encounter in enumerate(base.encounters):
        if encounter.facility_id != facility.pk or encounter.pk in billed_visits:
            continue
        patient = base.patients[i]
        start = datetime.fromisoformat(encounter.period["start"])
        order = base.service_requests[i]
        sample = (
            Specimen.objects.filter(
                service_request=order,
                status="available",
                collection__has_key="collected_date_time",
            )
            .order_by("received_time", "pk")
            .first()
        )
        collected_at = None
        if sample and sample.collection.get("collected_date_time"):
            collected_at = datetime.fromisoformat(
                sample.collection["collected_date_time"]
            )
        invoice_time = max(
            start + timedelta(minutes=30), order.created_date, collected_at or start
        ) + timedelta(minutes=5)
        payment_time = invoice_time + timedelta(minutes=25)
        account_state = i % 5
        # Five common states: a partially paid invoice, paid/closed, draft, issued, and accrued charges.
        invoice_status = ("issued", "balanced", "draft", "issued", None)[account_state]
        closed = account_state == 1
        account = base.put(
            "emr.Account",
            f"account-{i}",
            facility=facility,
            patient=patient,
            primary_encounter=encounter,
            name=f"Visit account · {patient.name}",
            status="inactive" if closed else "active",
            billing_status="closed_completed"
            if closed
            else ("billing" if invoice_status else "open"),
            service_period={
                "start": start.isoformat(),
                **({"end": payment_time.isoformat()} if closed else {}),
            },
            cached_items=[],
            calculated_at=start,
        )
        base.stamp(account, start)
        base.visit_accounts[encounter.pk] = account
        invoice = None
        if invoice_status:
            invoice = base.put(
                "emr.Invoice",
                f"invoice-{i}",
                facility=facility,
                patient=patient,
                account=account,
                number=f"D31-{fi + 1}-{i + 1001:05d}",
                title=f"Outpatient services · {patient.name}",
                note=f"Consultation and diagnostic services at {facility.name}.",
                status=invoice_status,
                issue_date=None if invoice_status == "draft" else invoice_time,
                charge_items=[],
                total_price_components=[],
                charge_items_copy=[],
                total_net=0,
                total_gross=0,
            )
            base.stamp(invoice, invoice_time)
        paid_at = payment_time if closed else None
        consultation = _charge(
            base,
            f"charge-{i}-0",
            definitions[0 if i % 4 else 1],
            order,
            account,
            start,
            invoice=invoice,
            paid_at=paid_at,
        )
        lab_lines = _lab_charges(
            base, i, order, account, invoice=invoice, paid_at=paid_at
        )
        collection_invoice = (
            invoice if collected_at and invoice_status != "draft" else None
        )
        collection = _charge(
            base,
            f"charge-{i}-2",
            definitions[2],
            order,
            account,
            collected_at or order.created_date,
            invoice=collection_invoice,
            paid_at=paid_at if collection_invoice else None,
            status="billable" if collected_at else "not_billable",
            note=f"Accession {sample.accession_identifier}"
            if collected_at
            else "Awaiting specimen collection.",
        )
        if invoice:
            invoice.charge_items = [
                item.pk
                for item in (consultation, *lab_lines, collection)
                if item.paid_invoice_id == invoice.pk
            ]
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
                payment = base.put(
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
                    location=base.locations[fi][0],
                    payment_datetime=payment_time,
                )
                base.stamp(payment, payment_time)
        sync_account_items(account)
        account.calculated_at = payment_time
        account.save(
            update_fields=[
                "total_billable_charge_items",
                "total_gross",
                "total_paid",
                "total_balance",
                "calculated_at",
            ]
        )


def _upgrade_catalogue_rates(base):
    """Correct the original catalogue templates without repricing posted charge snapshots."""
    titles = [test["charge_item_definition"]["title"] for test in LAB_TESTS]
    for definition in ChargeItemDefinition.objects.filter(
        facility__in=base.facilities, title__in=titles
    ):
        legacy_taxes = [
            part
            for part in definition.price_components
            if part.get("monetary_component_type") == "tax"
            and (part.get("code") or {}).get("system")
            == "http://ohc.network/codes/monetary/tax"
        ]
        rates = {
            (part["code"]["code"], Decimal(str(part.get("factor") or 0)))
            for part in legacy_taxes
        }
        # The old illustrative tariff stacked IGST and GST on the same lab order.
        # Match only the bundled combination. Leave locally configured rates alone.
        old_rates = {("igst", Decimal(6)), ("gst", Decimal(6))}
        changed = rates in (old_rates, old_rates | {("cgst", Decimal(3))})
        if changed:
            definition.price_components = [
                part for part in definition.price_components if part not in legacy_taxes
            ]
        for component in definition.price_components:
            code = component.get("code") or {}
            if (
                code.get("system") == "http://ohc.network/codes/monetary/discount"
                and component.get("monetary_component_type") == "discount"
                and not component.get("conditions")
                and code.get("code") in AGE_DISCOUNT_RULES
            ):
                component["conditions"] = AGE_DISCOUNT_RULES[code["code"]]
                changed = True
        if changed:
            definition.save(update_fields=["price_components"])


def load_billing(base, facility_id=None, patients=None, encounters=None):
    """Bill the shared fixture cohort, or populate the standalone catalogue example."""
    if facility_id is not None:
        load_catalogue_invoices(base, facility_id, patients, encounters)
        return

    # The stock setup has real accounts, invoices in all five statuses and their
    # payments. Never replace these or open a second primary account for the same visit.
    _upgrade_catalogue_rates(base)
    original_encounters = [encounter.pk for _, encounter in base.anchors["visits"]]
    generated_accounts = [
        stable_id("emr.Account", f"account-{i}")
        for i, encounter in enumerate(base.encounters)
        if encounter.pk in original_encounters
    ]
    billed_visits = set(
        Account.objects.filter(primary_encounter_id__in=original_encounters)
        .exclude(external_id__in=generated_accounts)
        .values_list("primary_encounter_id", flat=True)
    )
    base.visit_accounts = {}
    base.open_catalogue_accounts = set()
    for patient, encounter in base.anchors["visits"][:BILLING_ACCOUNTS]:
        accounts = Account.objects.filter(
            patient=patient,
            primary_encounter=encounter,
            facility=encounter.facility,
            status="active",
            invoice__number__startswith="#INV-",
            invoice__created_by=base.user,
        ).distinct()
        if accounts.count() == 1:
            account = accounts.get()
            base.visit_accounts[encounter.pk] = account
            base.open_catalogue_accounts.add(account.pk)
            index = base.encounters.index(encounter)
            _lab_charges(base, index, base.service_requests[index], account)
            sync_account_items(account)
            account.save(update_fields=["total_billable_charge_items"])
    base.visit_tariffs = {}
    for site, facility in enumerate(base.facilities):
        tariffs = _visit_tariffs(base, site)
        base.visit_tariffs[facility.pk] = tariffs
        _load_patient_accounts(base, site, tariffs, billed_visits)


def _pharmacy_invoice(base, key, dispense, account, at, *, credit=False):
    prefix = "CR" if credit else "RX"
    return base.put(
        "emr.Invoice",
        key,
        account=account,
        patient=dispense.patient,
        facility=account.facility,
        number=f"{prefix}-{str(dispense.external_id)[:8].upper()}",
        title="Pharmacy return" if credit else "Outpatient pharmacy",
        note=dispense.item.product.product_knowledge.name,
        issue_date=at,
        status="issued" if credit else "balanced",
        is_refund=credit,
    )


def _post_pharmacy_invoice(base, invoice, charge, at):
    invoice.charge_items = [charge.pk]
    sync_invoice_items(invoice)
    invoice.save(
        update_fields=[
            "charge_items",
            "charge_items_copy",
            "total_price_components",
            "total_net",
            "total_gross",
        ]
    )
    base.stamp(invoice, at)


def _refresh_account(account, at):
    last_event = max(at, account.calculated_at) if account.calculated_at else at
    sync_account_items(account)
    account.calculated_at = last_event
    account.save(
        update_fields=[
            "total_billable_charge_items",
            "total_gross",
            "total_paid",
            "total_balance",
            "calculated_at",
        ]
    )


def link_pharmacy_charge(base, key, dispense, at):
    account = base.visit_accounts.get(dispense.encounter_id)
    if not account:
        return
    if dispense.charge_item_id and dispense.charge_item.external_id != stable_id(
        "emr.ChargeItem", f"pharmacy-issue-{key}"
    ):
        return
    # Existing catalogue invoices remain posted. A new issue can still accrue to
    # their open account. A completed counter sale on a new account gets a receipt.
    handed_over = dispense.when_handed_over
    invoice = None
    if handed_over and account.pk not in base.open_catalogue_accounts:
        invoice = _pharmacy_invoice(
            base, f"pharmacy-sale-{key}", dispense, account, handed_over
        )
    charge = _charge(
        base,
        f"pharmacy-issue-{key}",
        dispense.item.product.charge_item_definition,
        dispense,
        account,
        at,
        quantity=dispense.quantity,
        invoice=invoice,
        paid_at=handed_over if invoice else None,
        resource_type=ChargeItemResourceOptions.medication_dispense.value,
        performer=dispense.authorizing_request.requester
        if dispense.authorizing_request
        else dispense.created_by,
    )
    if dispense.charge_item_id != charge.pk:
        dispense.charge_item = charge
        dispense.save(update_fields=["charge_item"])
    if invoice:
        _post_pharmacy_invoice(base, invoice, charge, handed_over)
        receipt = base.put(
            "emr.PaymentReconciliation",
            f"pharmacy-receipt-{key}",
            account=account,
            facility=account.facility,
            target_invoice=invoice,
            reconciliation_type="payment",
            status="active",
            kind="deposit",
            issuer_type="patient",
            outcome="complete",
            amount=invoice.total_gross,
            tendered_amount=invoice.total_gross,
            returned_amount=0,
            method="cash",
            location=dispense.location,
            payment_datetime=handed_over,
            reference_number=invoice.number,
        )
        base.stamp(receipt, handed_over)
    _refresh_account(account, handed_over or at)


def credit_pharmacy_return(base, key, dispense, order, qty, at):
    account = base.visit_accounts.get(dispense.encounter_id)
    if not account:
        return
    invoice_key = f"pharmacy-credit-{key}"
    if order.patient_invoice_id and order.patient_invoice.external_id != stable_id(
        "emr.Invoice", invoice_key
    ):
        return
    # CARE issues a negative invoice for accepted returns. Cash reimbursement is
    # a later action. Use the same visit account as the original dispensing.
    credit = _pharmacy_invoice(base, invoice_key, dispense, account, at, credit=True)
    line = _charge(
        base,
        f"pharmacy-return-line-{key}",
        dispense.item.product.charge_item_definition,
        dispense,
        account,
        at,
        quantity=qty,
        reverse=True,
        invoice=credit,
        performer=order.created_by,
        note=f"Return of {dispense.item.product.product_knowledge.name}",
    )
    _post_pharmacy_invoice(base, credit, line, at)
    order.patient_invoice = credit
    order.save(update_fields=["patient_invoice"])
    _refresh_account(account, at)

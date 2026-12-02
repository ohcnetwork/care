from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from care.emr.models.account import Account
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.resources.account.sync_items import sync_account_items
from care.emr.resources.charge_item.sync_charge_item_costs import sync_charge_item_costs
from care.emr.resources.invoice.sync_items import sync_invoice_items
from care.fixtures.cohort import stable_id
from care.fixtures.constants import build_price_components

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


def _load_patient_accounts(base, fi, definitions, billed_visits):
    facility = base.facilities[fi]
    for i, encounter in enumerate(base.encounters):
        if encounter.facility_id != facility.pk or encounter.pk in billed_visits:
            continue
        patient = base.patients[i]
        start = datetime.fromisoformat(encounter.period["start"])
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
                **({"end": (start + timedelta(hours=2)).isoformat()} if closed else {}),
            },
            cached_items=[],
            calculated_at=start,
        )
        base.stamp(account, start)
        invoice = None
        if invoice_status:
            invoice = base.put(
                "emr.Invoice",
                f"invoice-{i}",
                facility=facility,
                patient=patient,
                account=account,
                number=f"D31-{fi + 1}-{i + 1001:05d}",
                title=f"Visit {i + 1001} · Clinical services",
                note="Itemized services for this visit.",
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
            base.stamp(invoice, start + timedelta(minutes=35))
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
            charge = base.put(
                "emr.ChargeItem",
                f"charge-{i}-{j}",
                facility=facility,
                patient=patient,
                account=account,
                encounter=encounter,
                title=tariff.title,
                performer_actor=base.user,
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
            base.stamp(charge, start + timedelta(minutes=10 + j * 5))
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
                    payment_datetime=start + timedelta(hours=1),
                )
                base.stamp(payment, start + timedelta(hours=1))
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


def load_billing(base, facility_id=None, patients=None, encounters=None):
    """Bill the shared fixture cohort, or populate the standalone catalogue example."""
    if facility_id is not None:
        load_catalogue_invoices(base, facility_id, patients, encounters)
        return

    # The stock setup has real accounts, invoices in all five statuses and their
    # payments. Never replace these or open a second primary account for the same visit.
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
    base.visit_tariffs = {}
    for site, facility in enumerate(base.facilities):
        tariffs = _visit_tariffs(base, site)
        base.visit_tariffs[facility.pk] = tariffs
        _load_patient_accounts(base, site, tariffs, billed_visits)

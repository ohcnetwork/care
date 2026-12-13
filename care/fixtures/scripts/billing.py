from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal

from care.emr.models.account import Account
from care.emr.models.charge_item import ChargeItem
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.invoice import Invoice
from care.emr.resources.account.sync_items import sync_account_items
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.emr.resources.charge_item.spec import ChargeItemResourceOptions
from care.emr.resources.invoice.sync_items import sync_invoice_items
from care.fixtures.base import slugify
from care.fixtures.billing import BILLING_ACCOUNTS
from care.fixtures.constants import (
    AGE_DISCOUNT_RULES,
    LAB_TESTS,
    build_price_components,
)
from care.fixtures.scripts.cohort import stable_id
from care.fixtures.scripts.network import attending_clinician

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
    ("inpatient-review", "Inpatient consultation", 850),
    ("emergency-assessment", "Emergency assessment", 700),
)


def _visit_tariffs(base, fi):
    facility = base.facilities[fi]
    definitions = {}
    for slug, title, amount in TARIFFS:
        definitions[slug] = base.put(
            "emr.ChargeItemDefinition",
            f"tariff-{fi}-{slug}",
            facility=facility,
            slug=f"f-{facility.external_id}-demo-{slug}",
            title=title,
            status="active",
            price_components=build_price_components(
                amount,
                extra=[{"monetary_component_type": "tax", "factor": "0", "code": GST}],
            ),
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
    # Only an unbilled charge or a line on this same draft can be repriced.
    protected = ChargeItem.objects.filter(
        external_id=stable_id("emr.ChargeItem", key)
    ).exclude(paid_invoice=None, status="billable")
    if invoice and invoice.status == "draft":
        protected = protected.exclude(paid_invoice=invoice)
    if existing := protected.first():
        # Older collection fees had an accession but no link to the requisition.
        if resource_type and not existing.service_resource_id:
            existing.service_resource = resource_type
            existing.service_resource_id = str(order.external_id)
            existing.save(update_fields=["service_resource", "service_resource_id"])
        return existing
    encounter = order.encounter if order else account.primary_encounter
    calculated = apply_charge_item_definition(
        deepcopy(definition) if reverse else definition,
        account.patient,
        account.facility,
        encounter=encounter,
        account=account,
        quantity=quantity,
        reverse=reverse,
    )
    charge = base.put(
        "emr.ChargeItem",
        key,
        facility=account.facility,
        encounter=encounter,
        patient=account.patient,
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


def _lab_charges(base, index, order, sample, account, *, invoice=None, paid_at=None):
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
    if sample.status == "available":
        charges.append(
            _charge(
                base,
                f"charge-{index}-2",
                base.visit_tariffs[order.facility_id]["sample-processing"],
                order,
                account,
                datetime.fromisoformat(sample.collection["collected_date_time"]),
                invoice=invoice,
                paid_at=paid_at,
                resource_type=ChargeItemResourceOptions.service_request.value,
                performer=sample.created_by,
                note=f"Accession {sample.accession_identifier}",
            )
        )
    return charges


def _visit_lab_charges(base, encounter, index, account, *, invoice=None, paid_at=None):
    charges = []
    for position, (order, sample) in enumerate(base.lab_orders[encounter.pk]):
        # Preserve the stable billing keys of the primary requisition on replay.
        key = index if position == 0 else str(order.external_id)
        charges.extend(
            _lab_charges(
                base, key, order, sample, account, invoice=invoice, paid_at=paid_at
            )
        )
    return charges


def _load_patient_accounts(base, fi, definitions, billed_visits):
    facility = base.facilities[fi]
    for i, encounter in enumerate(base.encounters):
        if encounter.facility_id != facility.pk or encounter.pk in billed_visits:
            continue
        existing = _posted_invoice(f"invoice-{i}")
        if existing:
            account = existing.account
            base.visit_accounts[encounter.pk] = account
            # Later services can accrue separately from the posted visit invoice.
            _visit_lab_charges(base, encounter, i, account)
            _refresh_account(account, existing.issue_date or existing.created_date)
            continue
        patient = base.patients[i]
        start = datetime.fromisoformat(encounter.period["start"])
        last_service = max(
            (sample.created_date for _, sample in base.lab_orders[encounter.pk]),
            default=start,
        )
        invoice_time = max(start + timedelta(minutes=30), last_service) + timedelta(
            minutes=5
        )
        payment_time = invoice_time + timedelta(minutes=25)
        account_state = i % 5
        # Five common states: a partially paid invoice, paid/closed, draft, issued, and accrued charges.
        invoice_status = ("issued", "balanced", "draft", "issued", None)[account_state]
        settled = account_state == 1
        closed = settled and encounter.status == "completed"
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
        tariff = {
            "imp": "inpatient-review",
            "emer": "emergency-assessment",
            "obsenc": "specialty-review",
        }.get(
            encounter.encounter_class,
            "follow-up" if base.cases[i].chronic else "outpatient-consultation",
        )
        consultation_type = definitions[tariff]
        invoice = None
        if invoice_status:
            invoice = base.put(
                "emr.Invoice",
                f"invoice-{i}",
                facility=facility,
                patient=patient,
                account=account,
                number=f"D31-{fi + 1}-{i + 1001:05d}",
                title=f"{consultation_type.title} · {patient.name}",
                note=f"Visit to {facility.name}.",
                status=invoice_status,
                issue_date=None if invoice_status == "draft" else invoice_time,
                charge_items=[],
                total_price_components=[],
                charge_items_copy=[],
                total_net=0,
                total_gross=0,
            )
            base.stamp(invoice, invoice_time)
        paid_at = payment_time if settled else None
        consultation = _charge(
            base,
            f"charge-{i}-0",
            consultation_type,
            None,
            account,
            start,
            invoice=invoice,
            paid_at=paid_at,
            performer=attending_clinician(base, encounter),
        )
        items = [
            consultation,
            *_visit_lab_charges(
                base, encounter, i, account, invoice=invoice, paid_at=paid_at
            ),
        ]
        if invoice:
            invoice.charge_items = [
                item.pk for item in items if item.paid_invoice_id == invoice.pk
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
                    if settled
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
    slugs = [
        ChargeItemDefinition.calculate_slug_from_facility(
            facility.external_id, slugify(test["charge_item_definition"]["title"])
        )
        for facility in base.facilities
        for test in LAB_TESTS
    ]
    for definition in ChargeItemDefinition.objects.filter(
        facility__in=base.facilities, slug__in=slugs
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


def load_visit_accounts(base):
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
    base.visit_tariffs = {
        facility.pk: _visit_tariffs(base, site)
        for site, facility in enumerate(base.facilities)
    }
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
            _visit_lab_charges(base, encounter, index, account)
            sync_account_items(account)
            account.save(update_fields=["total_billable_charge_items"])
    for site, facility in enumerate(base.facilities):
        _load_patient_accounts(
            base, site, base.visit_tariffs[facility.pk], billed_visits
        )
    for encounter in base.prior_encounters.values():
        if base.lab_orders[encounter.pk]:
            account = prior_visit_account(base, encounter)
            _visit_lab_charges(base, encounter, encounter.external_id, account)
            _refresh_account(account, base.lab_orders[encounter.pk][-1][1].created_date)


def prior_visit_account(base, encounter):
    if account := base.visit_accounts.get(encounter.pk):
        return account
    start = datetime.fromisoformat(encounter.period["start"])
    account = base.put(
        "emr.Account",
        f"prior-account-{encounter.external_id}",
        patient=encounter.patient,
        facility=encounter.facility,
        primary_encounter=encounter,
        name=f"Visit account · {encounter.patient.name}",
        status="active",
        billing_status="open",
        service_period=encounter.period,
        calculated_at=start,
    )
    base.stamp(account, start)
    _charge(
        base,
        f"prior-consultation-{encounter.external_id}",
        base.visit_tariffs[encounter.facility_id]["follow-up"],
        None,
        account,
        start,
        performer=attending_clinician(base, encounter),
    )
    base.visit_accounts[encounter.pk] = account
    return account


def _posted_invoice(key):
    return (
        Invoice.objects.filter(external_id=stable_id("emr.Invoice", key))
        .exclude(status="draft")
        .select_related("account")
        .first()
    )


def _pharmacy_invoice(base, key, dispense, account, at, *, credit=False):
    prefix = "CR" if credit else "RX"
    return base.put(
        "emr.Invoice",
        key,
        account=account,
        patient=dispense.patient,
        facility=account.facility,
        number=f"{prefix}-{str(dispense.external_id)[:8].upper()}",
        title="Pharmacy return" if credit else "Pharmacy dispensing",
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


def retire_unissued_pharmacy_charges(base, keys):
    # Withdraw the accrued charge alongside its unissued fixture dispense.
    if not base.cohort_exists or not keys:
        return
    charges = ChargeItem.objects.filter(
        external_id__in=[
            stable_id("emr.ChargeItem", f"pharmacy-issue-{key}") for key in keys
        ],
        paid_invoice=None,
        status="billable",
    )
    accounts = set(charges.values_list("account_id", flat=True))
    charges.update(deleted=True)
    for account in Account.objects.filter(pk__in=accounts):
        _refresh_account(account, base.at)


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
    if dispense.charge_item_id and dispense.charge_item.paid_invoice_id:
        return
    sale_key = f"pharmacy-sale-{key}"
    if _posted_invoice(sale_key):
        return
    handed_over = dispense.when_handed_over
    invoice = None
    if handed_over and account.pk not in base.open_catalogue_accounts:
        invoice = _pharmacy_invoice(base, sale_key, dispense, account, handed_over)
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
        performer=dispense.created_by,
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
    if _posted_invoice(invoice_key):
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

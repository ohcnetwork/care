import os
from datetime import date
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase, override_settings

from care.emr.models.charge_item import ChargeItem
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.inventory_item import InventoryItem
from care.emr.models.invoice import Invoice
from care.emr.models.medication_dispense import MedicationDispense
from care.emr.models.payment_reconciliation import PaymentReconciliation
from care.emr.models.supply_delivery import DeliveryOrder, SupplyDelivery
from care.emr.resources.invoice.return_items_invoice import cancel_return_invoice
from care.fixtures.scripts.billing import credit_pharmacy_return, link_pharmacy_charge
from care.fixtures.scripts.cohort import DefaultCohort, stable_id
from care.fixtures.scripts.medications import record_return


def seeded(model, key):
    return model.objects.get(external_id=stable_id(f"emr.{model.__name__}", key))


@override_settings(DEBUG=True, IS_PRODUCTION=False)
class BillingReplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch.dict(
            os.environ,
            CARE_DEMO_PATIENTS="33",
            CARE_DEMO_DATE="2025-06-09",
            CARE_DEMO_FILES="0",
        ):
            call_command("load_fixtures", stdout=StringIO())

    def test_pharmacy_preserves_posted_sale_receipt_and_credit_after_price_change(self):
        dispense = seeded(MedicationDispense, "dispense-0")
        account = dispense.charge_item.account
        base = DefaultCohort(SimpleNamespace(user=dispense.created_by))
        base.visit_accounts = {dispense.encounter_id: account}
        base.open_catalogue_accounts = set()
        sale = dispense.charge_item.paid_invoice
        receipt = PaymentReconciliation.objects.get(target_invoice=sale)
        order = seeded(DeliveryOrder, "return-0")
        credit = order.patient_invoice
        debit_line = dispense.charge_item
        credit_line = ChargeItem.objects.get(paid_invoice=credit)
        billed = (debit_line.total_price, sale.total_gross, sale.charge_items_copy)
        credited = (
            credit_line.total_price,
            credit.total_gross,
            credit.charge_items_copy,
        )
        definition = dispense.item.product.charge_item_definition
        for part in definition.price_components:
            if part["monetary_component_type"] == "base":
                part["amount"] = "500"
        definition.save(update_fields=["price_components"])
        link_pharmacy_charge(base, 0, dispense, dispense.when_prepared)
        credit_pharmacy_return(base, 0, dispense, order, 1, credit.issue_date)
        for row in (sale, receipt, credit, debit_line, credit_line):
            row.refresh_from_db()
        with self.subTest(document="sale and receipt"):
            self.assertEqual(
                (debit_line.total_price, sale.total_gross, sale.charge_items_copy),
                billed,
            )
            self.assertEqual(
                (receipt.amount, receipt.tendered_amount), (billed[1], billed[1])
            )
        with self.subTest(document="issued credit"):
            self.assertEqual(
                (credit_line.total_price, credit.total_gross, credit.charge_items_copy),
                credited,
            )

    def test_return_without_visit_account_does_not_restock_the_lot(self):
        dispense = seeded(MedicationDispense, "dispense-0")
        base = DefaultCohort(SimpleNamespace(user=dispense.created_by))
        base.visit_accounts = {}
        record_return(base, "no-account", dispense, dispense.created_by, accepted=True)
        line = seeded(SupplyDelivery, "return-line-no-account")
        self.assertEqual(
            (line.status, line.order.status, line.order.patient_invoice_id),
            ("in_progress", "draft", None),
        )

    def test_replay_keeps_issued_visits_and_operator_billed_labs(self):
        invoice = seeded(Invoice, "invoice-2")
        invoice.status = "issued"
        invoice.issue_date = invoice.created_date
        invoice.save(update_fields=["status", "issue_date"])
        snapshot = invoice.charge_items_copy

        lab_charge = seeded(ChargeItem, "charge-3-1")
        local_rates = [
            {
                "monetary_component_type": "discount",
                "code": {
                    "code": "child",
                    "system": "http://ohc.network/codes/monetary/discount",
                },
            }
        ]
        local_definition = ChargeItemDefinition.objects.create(
            facility=lab_charge.facility,
            title=lab_charge.charge_item_definition.title,
            slug="local-lab-rate",
            status="active",
            price_components=local_rates,
        )
        cashier_invoice = Invoice.objects.create(
            account=lab_charge.account,
            patient=lab_charge.patient,
            facility=lab_charge.facility,
            charge_items=[lab_charge.pk],
            status="issued",
            total_gross=lab_charge.total_price,
        )
        lab_charge.paid_invoice = cashier_invoice
        lab_charge.status = "billed"
        lab_charge.save(update_fields=["paid_invoice", "status"])

        call_command("load_fixtures", stdout=StringIO())
        with self.subTest(document="visit invoice issued by cashier"):
            invoice.refresh_from_db()
            self.assertEqual(
                (invoice.status, invoice.issue_date, invoice.charge_items_copy),
                ("issued", invoice.created_date, snapshot),
            )
        with self.subTest(document="locally configured tariff"):
            local_definition.refresh_from_db()
            self.assertEqual(local_definition.price_components, local_rates)
        with self.subTest(document="invoiced lab"):
            lab_charge.refresh_from_db()
            self.assertEqual(
                (lab_charge.status, lab_charge.paid_invoice_id),
                ("billed", cashier_invoice.pk),
            )

    def test_replay_keeps_operator_dispenses_returns_and_stock_history(self):
        primary = seeded(MedicationDispense, "dispense-3")
        prior = seeded(MedicationDispense, "dispense-prior-8")
        local_charge = ChargeItem.objects.create(
            title="Cashier sale",
            patient=prior.patient,
            facility=prior.encounter.facility,
            encounter=prior.encounter,
            account=prior.charge_item.account,
            status="billed",
        )
        prior.charge_item = local_charge
        alternate_lot = (
            InventoryItem.objects.filter(
                location=prior.location,
                product__product_knowledge=prior.item.product.product_knowledge,
            )
            .exclude(pk=prior.item_id)
            .get()
        )
        # Receive the corrected lot at the counter before issuing the refill.
        receipt = DeliveryOrder.objects.create(
            destination=prior.location, status="completed", name="Counter delivery"
        )
        SupplyDelivery.objects.create(
            order=receipt,
            supplied_item=alternate_lot.product,
            supplied_inventory_item=alternate_lot,
            supplied_item_quantity=prior.quantity + 5,
            status="completed",
            delivery_type="product",
            supplied_item_condition="normal",
        )
        remaining = alternate_lot.net_content + 5
        prior.item = alternate_lot
        prior.save(update_fields=["charge_item", "item"])
        # The cashier replaced the original pharmacy charge with a separate sale.
        locally_billed = primary.charge_item
        locally_billed.pk = None
        locally_billed.external_id = uuid4()
        locally_billed.save()
        primary.charge_item = locally_billed
        primary.save(update_fields=["charge_item"])
        primary_fills = list(
            MedicationDispense.objects.filter(encounter=primary.encounter).values_list(
                "pk", flat=True
            )
        )

        returned = seeded(DeliveryOrder, "return-0")
        returned.status = "entered_in_error"
        returned.save(update_fields=["status"])
        cancel_return_invoice(returned)
        credit = returned.patient_invoice

        # An adopted stock patient's corrected age prevents any new adult orders.
        previous = seeded(MedicationDispense, "dispense-12")
        previous.patient.date_of_birth = date(2015, 1, 1)
        previous.patient.save(update_fields=["date_of_birth"])
        unissued = seeded(MedicationDispense, "dispense-6")
        unissued.patient.date_of_birth = date(2015, 1, 1)
        unissued.patient.save(update_fields=["date_of_birth"])
        call_command("load_fixtures", stdout=StringIO())
        with self.subTest(document="finalized primary fill"):
            self.assertCountEqual(
                MedicationDispense.objects.filter(
                    encounter=primary.encounter
                ).values_list("pk", flat=True),
                primary_fills,
            )
        with self.subTest(document="prior refill"):
            prior.refresh_from_db()
            alternate_lot.refresh_from_db()
            self.assertEqual(alternate_lot.net_content, remaining)
            self.assertEqual(
                (prior.charge_item_id, prior.item_id),
                (local_charge.pk, alternate_lot.pk),
            )
        with self.subTest(document="cancelled return"):
            returned.refresh_from_db()
            credit.refresh_from_db()
            self.assertEqual(
                (returned.status, credit.status), ("entered_in_error", "cancelled")
            )
            self.assertEqual(
                SupplyDelivery.objects.get(order=returned).status, "entered_in_error"
            )
        with self.subTest(document="unissued adult prescription"):
            self.assertFalse(MedicationDispense.objects.filter(pk=unissued.pk).exists())
            self.assertFalse(
                ChargeItem.objects.filter(pk=unissued.charge_item_id).exists()
            )
        with self.subTest(document="existing adult prescription"):
            self.assertTrue(
                MedicationDispense.objects.filter(
                    pk=previous.pk, charge_item__paid_invoice__status="balanced"
                ).exists()
            )
            self.assertEqual(
                previous.patient.medicationrequest_set.filter(
                    encounter=previous.encounter
                ).count(),
                1,
            )

    def test_short_inpatient_course_and_partial_outpatient_supply(self):
        inpatient = seeded(MedicationDispense, "dispense-27")
        partial = seeded(MedicationDispense, "dispense-2")
        for fill, expected in ((inpatient, "complete"), (partial, "partial")):
            with self.subTest(state=expected):
                self.assertEqual(fill.authorizing_request.dispense_status, expected)
                prescribed_days = fill.dosage_instruction[0]["timing"]["repeat"][
                    "bounds_duration"
                ]["value"]
                if expected == "complete":
                    self.assertEqual(fill.days_supply, prescribed_days)
                else:
                    self.assertLess(fill.days_supply, prescribed_days)

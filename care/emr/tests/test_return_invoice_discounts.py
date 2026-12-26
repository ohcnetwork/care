from decimal import Decimal

from django.db import transaction

from care.emr.models.charge_item import ChargeItem
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.emr.tests.test_return_invoice_idempotency import ReturnInvoiceFixtures
from care.utils.tests.base import CareAPITestBase


class ReturnInvoiceDiscountTests(ReturnInvoiceFixtures, CareAPITestBase):
    def assert_refund_matches_sale(self, order, discounts, expected):
        definition = self.stock.product.charge_item_definition
        definition.price_components = [
            {"monetary_component_type": "base", "amount": "100"},
            *({"monetary_component_type": "discount", **d} for d in discounts),
        ]
        definition.discount_configuration = {
            "max_applicable": 1,
            "applicability_order": order,
        }
        definition.save()
        sale = apply_charge_item_definition(definition, self.patient, self.facility)
        self.assertEqual(sale.total_price, Decimal(expected))

        invoice = self.complete_order()

        self.assertEqual(invoice.total_gross, -sale.total_price)
        refund = ChargeItem.objects.get(pk=invoice.charge_items[0])
        self.assertEqual(refund.total_price, -sale.total_price)

    def test_refund_uses_the_highest_discount_of_the_sale(self):
        self.assert_refund_matches_sale(
            "total_desc", [{"factor": "10"}, {"factor": "30"}], 70
        )

    def test_refund_uses_the_lowest_discount_of_the_sale(self):
        self.assert_refund_matches_sale(
            "total_asc", [{"amount": "30"}, {"amount": "10"}], 90
        )

    def test_negative_discount_is_ordered_by_its_signed_amount(self):
        discounts = [{"amount": "-30"}, {"amount": "10"}]
        for order, expected in [("total_desc", 90), ("total_asc", 130)]:
            with self.subTest(order=order), transaction.atomic():
                self.assert_refund_matches_sale(order, discounts, expected)
                transaction.set_rollback(True)
            self.order.refresh_from_db()
            self.delivery.refresh_from_db()

    def test_negative_price_that_is_not_a_refund_keeps_the_signed_order(self):
        definition = self.stock.product.charge_item_definition
        definition.price_components = [
            {"monetary_component_type": "base", "amount": "-100"},
            {"monetary_component_type": "discount", "amount": "-20"},
            {"monetary_component_type": "discount", "amount": "-50"},
        ]
        definition.discount_configuration = {
            "max_applicable": 1,
            "applicability_order": "total_desc",
        }
        item = apply_charge_item_definition(
            definition, self.patient, self.facility, negative_allowed=True
        )
        self.assertEqual(item.total_price, Decimal(-80))

from decimal import Decimal

from django.test import SimpleTestCase, override_settings

from care.emr.reports.renderer.template_engine import TemplateEngine


class TemplateCurrencyFilterTests(SimpleTestCase):
    def setUp(self):
        self.engine = TemplateEngine()

    def render_currency(self, amount):
        return self.engine.render("{{ amount|currency }}", {"amount": amount})

    def test_non_numeric_text_is_returned_unchanged(self):
        for value in ("Waived", "N/A"):
            with self.subTest(value=value):
                self.assertEqual(self.render_currency(value), value)

    def test_numeric_values_are_still_formatted(self):
        self.assertEqual(self.render_currency("1234.5"), "₹1,234.50")

    @override_settings(ACCOUNTING_ROUNDING_METHOD="care.utils.rounding.RoundingHalfUp")
    def test_amounts_are_rounded_to_the_nearest_paisa(self):
        for amount, expected in (
            ("99.994", "₹99.99"),
            ("99.996", "₹100"),
            ("0.999", "₹1"),
            ("999.999", "₹1,000"),
            ("99999.996", "₹1,00,000"),
            ("-99.996", "-₹100"),
            ("10.125", "₹10.13"),
            ("-0.001", "₹0"),
        ):
            with self.subTest(amount=amount):
                self.assertEqual(self.render_currency(Decimal(amount)), expected)

    @override_settings(ACCOUNTING_ROUNDING_METHOD="care.utils.rounding.RoundingDown")
    def test_amounts_use_the_accounting_rounding_method(self):
        self.assertEqual(self.render_currency(Decimal("99.996")), "₹99.99")

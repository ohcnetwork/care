from decimal import Decimal

from django.test import SimpleTestCase, override_settings
from pydantic import ValidationError

from care.emr.resources.common.monetary_component import (
    MonetaryComponents,
    MonetaryComponentsWithoutBase,
    MonetaryComponentType,
)


@override_settings(
    ACCOUNTING_PRECISION=2,
    ACCOUNTING_ROUNDING_METHOD="care.utils.rounding.RoundingHalfUp",
)
class MonetaryComponentTaxIncludedTests(SimpleTestCase):
    def test_accepts_percentage_tax_factor_matching_base_amount(self):
        components = [
            {
                "monetary_component_type": MonetaryComponentType.base.value,
                "amount": Decimal(100),
                "tax_included_amount": Decimal(82),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "factor": Decimal(18),
            },
        ]
        for model in (MonetaryComponentsWithoutBase, MonetaryComponents):
            with self.subTest(model=model.__name__):
                parsed = model.model_validate(components)
                self.assertEqual(parsed.root[0].amount, Decimal(100))
                self.assertEqual(parsed.root[0].tax_included_amount, Decimal(82))
                self.assertEqual(parsed.root[1].factor, Decimal(18))

    def test_rejects_fractional_tax_factor_for_percentage_gap(self):
        components = [
            {
                "monetary_component_type": MonetaryComponentType.base.value,
                "amount": Decimal(100),
                "tax_included_amount": Decimal(82),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "factor": Decimal("0.18"),
            },
        ]
        for model in (MonetaryComponentsWithoutBase, MonetaryComponents):
            with (
                self.subTest(model=model.__name__),
                self.assertRaisesRegex(
                    ValidationError,
                    "Total tax amount must be equal to base price component amount.",
                ),
            ):
                model.model_validate(components)

    def test_accepts_multiple_percentage_tax_factors(self):
        components = [
            {
                "monetary_component_type": MonetaryComponentType.base.value,
                "amount": Decimal(100),
                "tax_included_amount": Decimal(82),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "factor": Decimal(9),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "factor": Decimal(9),
            },
        ]
        parsed = MonetaryComponents.model_validate(components)
        self.assertEqual(
            [component.factor for component in parsed.root[1:]],
            [Decimal(9), Decimal(9)],
        )

    def test_accepts_fixed_tax_amount(self):
        components = [
            {
                "monetary_component_type": MonetaryComponentType.base.value,
                "amount": Decimal(100),
                "tax_included_amount": Decimal(82),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "amount": Decimal(18),
            },
        ]
        parsed = MonetaryComponents.model_validate(components)
        self.assertEqual(parsed.root[1].amount, Decimal(18))

    def test_rounds_percentage_tax_factor_with_accounting_precision(self):
        components = [
            {
                "monetary_component_type": MonetaryComponentType.base.value,
                "amount": Decimal("99.99"),
                "tax_included_amount": Decimal("81.99"),
            },
            {
                "monetary_component_type": MonetaryComponentType.tax.value,
                "factor": Decimal(18),
            },
        ]
        parsed = MonetaryComponents.model_validate(components)
        self.assertEqual(parsed.root[0].amount, Decimal("99.99"))
        self.assertEqual(parsed.root[0].tax_included_amount, Decimal("81.99"))
        self.assertEqual(parsed.root[1].factor, Decimal(18))

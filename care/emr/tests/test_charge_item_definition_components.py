from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from care.emr.resources.charge_item import apply_charge_item_definition as module
from care.emr.resources.charge_item.apply_charge_item_definition import (
    generate_negative_charge_item_definition,
)


class NegativeChargeItemDefinitionTest(SimpleTestCase):
    def test_negating_returns_new_components_and_leaves_the_input_alone(self):
        components = [{"monetary_component_type": "base", "amount": "100.00"}]

        negated = generate_negative_charge_item_definition(components)

        self.assertEqual(["-100.00"], [component["amount"] for component in negated])
        self.assertEqual("100.00", components[0]["amount"])

    def test_negating_twice_keeps_the_same_result(self):
        components = [{"monetary_component_type": "base", "amount": "100.00"}]

        generate_negative_charge_item_definition(components)
        negated = generate_negative_charge_item_definition(components)

        self.assertEqual(["-100.00"], [component["amount"] for component in negated])

    def test_the_charge_item_takes_the_negated_amounts_and_the_definition_keeps_its_own(
        self,
    ):
        definition = SimpleNamespace(
            price_components=[
                {"monetary_component_type": "base", "amount": "100.00"}
            ],
            category=None,
            facility=SimpleNamespace(id=1),
            facility_id=1,
            discount_configuration=None,
            title="Consultation",
            description="",
        )

        with (
            patch.object(module, "ChargeItem") as charge_item,
            patch.object(module, "sync_charge_item_costs"),
            patch.object(module, "get_default_account", return_value=None),
            patch.object(module, "compute_global_components", side_effect=lambda _, components: components),
            patch.object(module, "compute_discount_configuration", return_value=None),
        ):
            module.apply_charge_item_definition(
                definition, patient=None, facility=None, reverse=True
            )

        components = charge_item.call_args.kwargs["unit_price_components"]
        self.assertEqual(["-100.00"], [component["amount"] for component in components])
        self.assertEqual("100.00", definition.price_components[0]["amount"])

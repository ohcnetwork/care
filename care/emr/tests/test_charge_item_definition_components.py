from django.test import SimpleTestCase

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

from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from pydantic import TypeAdapter, ValidationError

from care.emr.models.valueset import ValueSet
from care.emr.registries.care_valueset.care_valueset import SystemValueSet
from care.emr.resources.inventory.product_knowledge.spec import (
    BaseProductKnowledgeSpec,
)
from care.emr.resources.observation.valueset import (
    CARE_DOSAGE_UNITS,
    CARE_SPECIMEN_QUANTITY_UNITS,
    CARE_TIME_UNITS,
    CARE_UCUM_UNITS,
    UCUM_SYSTEM,
)

# The clients offer the units in this order and default to the first one.
UNIT_CODES = {
    CARE_DOSAGE_UNITS.slug: [
        "{tbl}",
        "g",
        "mg",
        "ug",
        "mL",
        "[drp]",
        "[iU]",
        "{count}",
    ],
    CARE_SPECIMEN_QUANTITY_UNITS.slug: ["mg", "g", "mL", "[drp]", "ug"],
    CARE_TIME_UNITS.slug: ["min", "h", "d", "wk", "mo", "a"],
}


class UnitValueSetTests(TestCase):
    def test_unit_valuesets_are_system_valuesets(self):
        system_slugs = {
            valueset.slug for valueset in SystemValueSet.get_all_valuesets()
        }
        self.assertLessEqual(UNIT_CODES.keys(), system_slugs)

    def test_sync_writes_the_ucum_units_in_order(self):
        call_command("sync_valueset")

        for slug, codes in UNIT_CODES.items():
            with self.subTest(slug=slug):
                valueset = ValueSet.objects.get(slug=slug)
                self.assertTrue(valueset.is_system_defined)
                self.assertEqual(valueset.status, "active")
                [include] = valueset.compose["include"]
                self.assertEqual(include["system"], UCUM_SYSTEM)
                self.assertEqual(
                    [concept["code"] for concept in include["concept"]], codes
                )


SNOMED_SYSTEM = "http://snomed.info/sct"
SNOMED_MG = {"system": SNOMED_SYSTEM, "code": "258684004", "display": "mg"}
UCUM_BOTTLE = {"system": UCUM_SYSTEM, "code": "{bottle}", "display": "bottle"}


def valuesets_holding(members):
    """A validate_valueset that finds each code in the valuesets listed for it."""

    def validate(field, slug, coding):
        if slug not in members.get((coding.system, coding.code), ()):
            err = "Code does not exist in the valueset"
            raise ValueError(err)
        return coding

    return validate


class ProductBaseUnitBindingTests(SimpleTestCase):
    """An instance may switch its dosage units to another terminology."""

    base_unit = TypeAdapter(
        BaseProductKnowledgeSpec.model_fields["base_unit"].annotation
    )

    def validate(self, coding):
        members = {
            (SNOMED_SYSTEM, "258684004"): {CARE_DOSAGE_UNITS.slug},
            (UCUM_SYSTEM, "{bottle}"): {CARE_UCUM_UNITS.slug},
        }
        with mock.patch(
            "care.emr.utils.valueset_coding_type.validate_valueset",
            side_effect=valuesets_holding(members),
        ):
            return self.base_unit.validate_python(coding)

    def test_accepts_a_unit_of_the_dosage_units(self):
        self.assertEqual(self.validate(SNOMED_MG).code, "258684004")

    def test_still_accepts_any_ucum_unit(self):
        self.assertEqual(self.validate(UCUM_BOTTLE).code, "{bottle}")

    def test_rejects_a_unit_of_neither(self):
        with self.assertRaises(ValidationError):
            self.validate({"system": SNOMED_SYSTEM, "code": "258702006"})

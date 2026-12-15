from django.core.management import call_command
from django.test import TestCase

from care.emr.models.valueset import ValueSet
from care.emr.registries.care_valueset.care_valueset import SystemValueSet
from care.emr.resources.observation.valueset import (
    CARE_DOSAGE_UNITS,
    CARE_SPECIMEN_QUANTITY_UNITS,
    CARE_TIME_UNITS,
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

from django.test import SimpleTestCase, override_settings

from care.emr.reports.context_builder.data_points.medication import (
    DosageInstructionContextBuilder,
)
from care.emr.reports.renderer.template_engine import TemplateEngine
from care.emr.resources.medication.request.spec import DosageInstruction


class ReportDosageInstructionContextTests(SimpleTestCase):
    def setUp(self):
        self.engine = TemplateEngine()

    @staticmethod
    def dosage_instruction(dose, duration):
        # Built through the request spec, so the values are stored the same way
        # as the dosage instructions saved by the medication request API.
        return DosageInstruction.model_validate(
            {
                "as_needed_boolean": False,
                "dose_and_rate": {
                    "type": "ordered",
                    "dose_quantity": {
                        "value": dose,
                        "unit": {"code": "tablet", "display": "tablet"},
                    },
                },
                "timing": {
                    "repeat": {
                        "frequency": 1,
                        "period": 1,
                        "period_unit": "d",
                        "bounds_duration": {"value": duration, "unit": "d"},
                    },
                },
            }
        ).model_dump(mode="json")

    def render(self, instruction):
        # Same expressions as the medication table of the bundled
        # "Treatment Summary" template in data/template_fixtures.json.
        return self.engine.render(
            "{{ di.dosage or '-' }}|{{ di.duration or '-' }}",
            {"di": DosageInstructionContextBuilder(context=instruction)},
        )

    def test_whole_numbers_saved_with_a_decimal_point_render_as_whole_numbers(self):
        for value in ("2.0", "2.00", 2.0):
            with self.subTest(value=value):
                instruction = self.dosage_instruction(value, value)
                self.assertEqual(self.render(instruction), "2 tablet|2 d")

    def test_whole_numbers_and_fractions_render_unchanged(self):
        self.assertEqual(self.render(self.dosage_instruction("2", "5")), "2 tablet|5 d")
        self.assertEqual(
            self.render(self.dosage_instruction("0.5", "5")), "0.5 tablet|5 d"
        )


class ReportDosageInstructionDurationBoundsTests(SimpleTestCase):
    @staticmethod
    def duration(bounds):
        instruction = DosageInstruction.model_validate(
            {
                "as_needed_boolean": False,
                "timing": {
                    "repeat": {"frequency": 1, "period": 1, "period_unit": "d"} | bounds
                },
            }
        ).model_dump(mode="json")
        return DosageInstructionContextBuilder(context=instruction).duration

    def test_range_with_one_unit(self):
        bounds = {
            "bounds_range": {
                "low": {"value": 5, "unit": "d"},
                "high": {"value": 7, "unit": "d"},
            }
        }
        self.assertEqual(self.duration(bounds), "5-7 d")

    def test_range_with_two_units(self):
        bounds = {
            "bounds_range": {
                "low": {"value": 5, "unit": "d"},
                "high": {"value": 2, "unit": "wk"},
            }
        }
        self.assertEqual(self.duration(bounds), "5 d - 2 wk")

    @override_settings(TIME_ZONE="Asia/Kolkata")
    def test_period_dates_render_in_local_time(self):
        # 20:00 UTC is the next day in IST.
        period = {"start": "2026-01-01T20:00:00Z", "end": "2026-01-07T20:00:00Z"}
        self.assertEqual(
            self.duration({"bounds_period": period}), "02/01/2026 to 08/01/2026"
        )

    def test_open_ended_periods(self):
        self.assertEqual(
            self.duration({"bounds_period": {"start": "2026-01-01T05:00:00Z"}}),
            "From 01/01/2026",
        )
        self.assertEqual(
            self.duration({"bounds_period": {"end": "2026-01-07T05:00:00Z"}}),
            "Until 07/01/2026",
        )

    def test_bounds_duration_wins_over_other_bounds(self):
        bounds = {
            "bounds_duration": {"value": 3, "unit": "d"},
            "bounds_range": {
                "low": {"value": 5, "unit": "d"},
                "high": {"value": 7, "unit": "d"},
            },
        }
        self.assertEqual(self.duration(bounds), "3 d")

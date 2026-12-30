from datetime import date

from dateutil.relativedelta import relativedelta
from django.utils import timezone

from care.utils.evaluators.evaluation_metric.base import EvaluationMetricBase
from care.utils.registries.evaluation_metric import (
    AllowedOperations,
    EvaluatorMetricsRegistry,
)


class PatientAgeMetric(EvaluationMetricBase):
    context = "patient"
    name = "patient_age"
    verbose_name = "Patient Age"
    allowed_operations = [
        AllowedOperations.in_range.value,
        AllowedOperations.equality.value,
    ]

    def get_value(self):
        start = self.context_object.date_of_birth or date(
            self.context_object.year_of_birth, 1, 1
        )
        end = (self.context_object.deceased_datetime or timezone.now()).date()
        return start, end

    def convert_value_to_units(self, value, value_type):
        start, end = value
        if value_type == "days":
            return (end - start).days
        age = relativedelta(end, start)
        if value_type == "years":
            return age.years
        if value_type == "months":
            return age.years * 12 + age.months
        raise ValueError("Invalid value type")

    def evaluate_in_range(self, rule):
        value = self.get_value()
        value_type = rule.get("value_type", "years")

        age = self.convert_value_to_units(value, value_type or "years")
        return age >= int(rule["min"]) and age <= int(rule["max"])

    def evaluate_equality(self, rule):
        value = self.get_value()
        value_type = rule.get("value_type", "years")
        age = self.convert_value_to_units(value, value_type or "years")
        return age == int(rule["value"])


EvaluatorMetricsRegistry.register(PatientAgeMetric)

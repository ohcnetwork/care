from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class EMRConfig(AppConfig):
    name = "care.emr"
    verbose_name = _("Electronic Medical Record")

    def ready(self):
        import care.action_evaluator
        import care.emr.cdss.events
        import care.emr.extensions
        import care.emr.metrics
        import care.emr.reports.context_builder
        import care.emr.signals  # noqa F401
        from care.utils.evaluators.evaluation_metric import EvaluationMetricBase  # noqa

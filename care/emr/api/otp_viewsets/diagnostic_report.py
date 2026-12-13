from django_filters import rest_framework as filters

from care.emr.api.otp_viewsets.base import (
    OTPBaseViewset,
    OTPClinicalReadScopeMixin,
    OTPResourceType,
    get_otp_read_queryset,
)
from care.emr.api.viewsets.base import EMRListMixin, EMRRetrieveMixin
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.observation import Observation
from care.emr.resources.diagnostic_report.otp import (
    OTPDiagnosticReportReadSpec,
    OTPDiagnosticReportRetrieveSpec,
)
from care.utils.filters.multiselect import MultiSelectFilter


class OTPDiagnosticReportFilters(filters.FilterSet):
    facility = filters.UUIDFilter(field_name="facility__external_id")
    status = MultiSelectFilter(field_name="status")
    encounter = filters.UUIDFilter(field_name="encounter__external_id")
    patient = filters.UUIDFilter(field_name="patient__external_id")
    created_date = filters.DateTimeFromToRangeFilter(field_name="created_date")


class OTPDiagnosticReportViewSet(
    OTPClinicalReadScopeMixin, EMRRetrieveMixin, OTPBaseViewset, EMRListMixin
):
    database_model = DiagnosticReport
    pydantic_read_model = OTPDiagnosticReportReadSpec
    pydantic_retrieve_model = OTPDiagnosticReportRetrieveSpec
    filterset_class = OTPDiagnosticReportFilters
    filter_backends = [filters.DjangoFilterBackend]
    resource_type = OTPResourceType.diagnostic_report

    def get_serializer_retrieve_context(self):
        return {
            "observations": get_otp_read_queryset(
                Observation.objects.all(), OTPResourceType.observation
            )
        }

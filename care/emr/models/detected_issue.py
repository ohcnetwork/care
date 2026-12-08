from django.db import models

from care.emr.models.base import EMRBaseModel


class DetectedIssue(EMRBaseModel):
    status = models.CharField(max_length=25)
    category = models.CharField(max_length=25)
    code = models.JSONField(null=True, blank=True)
    severity = models.CharField(max_length=25)
    # FHIR DetectedIssue.detail: what the issue is and why it matters.
    detail = models.TextField(null=True, blank=True)
    encounter = models.ForeignKey("emr.Encounter", on_delete=models.PROTECT)
    patient = models.ForeignKey(
        "emr.Patient", on_delete=models.PROTECT, null=False, blank=False
    )


class DetectedIssueMitigation(EMRBaseModel):
    detected_issue = models.ForeignKey(
        DetectedIssue, on_delete=models.CASCADE, related_name="mitigation"
    )
    note = models.TextField()
    status = models.CharField(max_length=25, default="active")
    entered_in_error_by = models.ForeignKey(
        "users.User", on_delete=models.PROTECT, null=True, blank=True
    )
    entered_in_error_at = models.DateTimeField(null=True, blank=True)


class DetectedIssueResource(EMRBaseModel):
    detected_issue = models.ForeignKey(
        DetectedIssue, on_delete=models.CASCADE, related_name="resources"
    )
    resource_type = models.CharField(max_length=100)
    resource_id = models.UUIDField()
    metadata = models.JSONField(default=dict)

    class Meta:
        constraints = [
            # Resource columns lead so this index also serves the by_resources lookup
            # (issues referencing given resources) as an index-only scan; lookups by
            # detected_issue use the foreign key's own index.
            models.UniqueConstraint(
                fields=["resource_type", "resource_id", "detected_issue"],
                condition=models.Q(deleted=False),
                name="unique_detected_issue_resource",
            )
        ]

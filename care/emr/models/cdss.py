from django.db import models


class CDSSRule(models.Model):
    slug = models.SlugField(max_length=100, unique=True)
    name = models.CharField(max_length=255)
    condition = models.JSONField()
    category = models.CharField(max_length=25)
    severity = models.CharField(max_length=25)
    enabled = models.BooleanField(default=False)

    def __str__(self):
        return self.slug


class CDSSRuleDependency(models.Model):
    rule = models.ForeignKey(
        CDSSRule, on_delete=models.CASCADE, related_name="dependencies"
    )
    resource_type = models.CharField(max_length=32)
    system = models.CharField(max_length=255)
    code = models.CharField(max_length=255)

    class Meta:
        constraints = [
            # The event lookup uses the leading columns of this index.
            models.UniqueConstraint(
                fields=["resource_type", "system", "code", "rule"],
                name="unique_cdss_rule_dependency",
            )
        ]

    def __str__(self):
        return f"{self.resource_type} {self.system} {self.code}"

from django.http import Http404
from django_filters import rest_framework as filters
from drf_spectacular.utils import extend_schema, extend_schema_view
from pydantic import ValidationError as PydanticValidationError
from rest_framework import mixins, serializers, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from care.emr.cdss.rules import RuleAlreadyExistsError, RuleDefinition, save_rule
from care.emr.models.cdss import CDSSRule


class CDSSRuleSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = CDSSRule
        fields = ("slug", "name", "category", "severity", "enabled")


class CDSSRuleFilter(filters.FilterSet):
    class Meta:
        model = CDSSRule
        fields = ("enabled",)


class DuplicateRule(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "A CDSS rule already uses this slug."


@extend_schema_view(list=extend_schema(responses=CDSSRuleSummarySerializer(many=True)))
class CDSSRuleViewSet(
    mixins.ListModelMixin,
    GenericViewSet,
):
    queryset = CDSSRule.objects.order_by("name", "slug")
    serializer_class = CDSSRuleSummarySerializer
    lookup_field = "slug"
    lookup_value_regex = r"[a-z0-9-]{1,100}"
    filter_backends = (filters.DjangoFilterBackend, SearchFilter)
    filterset_class = CDSSRuleFilter
    search_fields = ("name", "slug")

    def permissions_controller(self, request):
        return request.user.is_superuser

    def filter_queryset(self, queryset):
        if self.action == "list":
            return super().filter_queryset(queryset.defer("condition"))
        return queryset

    @staticmethod
    def serialize_rule(rule):
        return {
            **CDSSRuleSummarySerializer(rule).data,
            "condition": rule.condition,
        }

    @staticmethod
    def validate_rule(data):
        try:
            return RuleDefinition.model_validate(data)
        except PydanticValidationError as exc:
            error = exc.errors(include_url=False, include_input=False)[0]
            location = ".".join(map(str, error["loc"]))
            detail = error["msg"]
            raise ValidationError(
                {"detail": f"{location}: {detail}" if location else detail}
            ) from exc

    @extend_schema(responses=RuleDefinition)
    def retrieve(self, request, *args, **kwargs):
        return Response(self.serialize_rule(self.get_object()))

    @extend_schema(request=RuleDefinition, responses={201: RuleDefinition})
    def create(self, request, *args, **kwargs):
        definition = self.validate_rule(request.data)
        try:
            rule = save_rule(definition, operation="create", robust_index_refresh=True)
        except RuleAlreadyExistsError as exc:
            raise DuplicateRule from exc
        return Response(self.serialize_rule(rule), status=status.HTTP_201_CREATED)

    @extend_schema(request=RuleDefinition, responses=RuleDefinition)
    def update(self, request, slug, *args, **kwargs):
        definition = self.validate_rule(request.data)
        if definition.slug != slug:
            raise ValidationError({"detail": "The rule slug cannot change."})
        try:
            rule = save_rule(definition, operation="update", robust_index_refresh=True)
        except CDSSRule.DoesNotExist as exc:
            raise Http404 from exc
        return Response(self.serialize_rule(rule))

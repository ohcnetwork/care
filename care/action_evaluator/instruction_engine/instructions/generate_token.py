from django.core.exceptions import ValidationError as DjangoValidationError
from pydantic import UUID4, BaseModel, Field
from rest_framework.exceptions import ValidationError

from care.action_evaluator.context_engine.contexts.core import AppointmentContext
from care.action_evaluator.instruction_engine.base import (
    BaseInstruction,
    InstructionType,
)
from care.emr.registries.actions.instruction import ActionInstructionRegistry

# isort: off
# Authorization must load before the schedule spec to avoid a circular import
from care.security.authorization.base import AuthorizationController
from care.emr.resources.scheduling.schedule.spec import SchedulableResourceTypeOptions

# isort: on


class GenerateTokenInput(BaseModel):
    resource_type: SchedulableResourceTypeOptions = Field(
        title="Resource Type",
        description="The type of resource the token category belongs to.",
    )
    category: UUID4 = Field(
        title="Token Category",
        description="The token category a token is generated under.",
        json_schema_extra={
            "x-care-picker": "token_category",
            # Filter the category picker by the selected resource_type field
            "x-care-filter": {"resource_type": "resource_type"},
        },
    )
    note: str = Field(
        title="Note",
        description="Note attached to the generated token.",
    )


class GenerateTokenOutput(BaseModel):
    performed: bool
    token: int | None = None
    message: str


class GenerateTokenInstruction(BaseInstruction):
    """Generate a token for the appointment when the condition holds, in the
    appointment resource's system generated queue."""

    slug = "generate_token"
    context = AppointmentContext
    instruction_type = InstructionType.PERFORMED
    input_schema = GenerateTokenInput
    output_schema = GenerateTokenOutput

    def not_performed(self, message):
        return {"performed": False, "token": None, "message": message}

    def evaluate(self):
        from care.emr.api.viewsets.scheduling.booking import generate_booking_token

        booking = self.context
        if booking is None:
            return self.not_performed("No appointment to generate a token for")
        if not AuthorizationController.call(
            "can_write_booking", booking.token_slot.resource, self.user
        ):
            return self.not_performed(
                "You do not have permission to generate tokens for this appointment"
            )
        try:
            token = generate_booking_token(
                booking, self.inputs["category"], self.inputs.get("note")
            )
        except ValidationError as e:
            detail = e.detail if isinstance(e.detail, str) else str(e.detail[0])
            return self.not_performed(detail)
        return {
            "performed": True,
            "token": token.number,
            "message": f"Token {token.category.shorthand}-{token.number} generated",
        }

    @classmethod
    def authorize(cls, request, user, params: dict) -> bool:
        from care.emr.models.scheduling.token import TokenCategory

        try:
            resource_type = SchedulableResourceTypeOptions(params.get("resource_type"))
        except ValueError as e:
            err = f"Unknown resource type {params.get('resource_type')!r}"
            raise ValidationError(err) from e
        category_id = params.get("category")
        if not category_id:
            raise ValidationError("A token category is required")
        try:
            category = TokenCategory.objects.filter(external_id=category_id).first()
        except (ValueError, DjangoValidationError) as e:
            raise ValidationError("Invalid token category") from e
        if not category:
            raise ValidationError("The chosen token category does not exist")
        if category.resource_type != resource_type.value:
            err = (
                f"Token category \u201c{category.name}\u201d is not a "
                f"{resource_type.value} category"
            )
            raise ValidationError(err)
        return True


ActionInstructionRegistry.register(GenerateTokenInstruction)

from decimal import Decimal

from pydantic import UUID4, BaseModel, Field
from pydantic import ValidationError as PydanticValidationError
from rest_framework.exceptions import ValidationError

from care.action_evaluator.context_engine.contexts.core import (
    EncounterContext,
    EncounterQuestionnaireContext,
)
from care.action_evaluator.instruction_engine.base import (
    BaseInstruction,
    InstructionType,
)
from care.action_evaluator.instruction_engine.resolvers import resolve_encounter
from care.emr.registries.actions.instruction import ActionInstructionRegistry
from care.security.authorization.base import AuthorizationController


class ApplyChargeItemDefinitionInput(BaseModel):
    charge_item_definition: UUID4 = Field(
        title="Charge item definition",
        json_schema_extra={"x-care-picker": "charge_item_definition"},
    )
    quantity: Decimal = Field(title="Quantity", default=Decimal(1), gt=0)


class ApplyChargeItemOutput(BaseModel):
    performed: bool
    charge_item: str | None = None
    quantity: Decimal | None = None
    message: str


class BaseApplyChargeItemDefinitionInstruction(BaseInstruction):
    """Add a charge item to the encounter's account when the condition holds."""

    instruction_type = InstructionType.PERFORMED
    input_schema = ApplyChargeItemDefinitionInput
    output_schema = ApplyChargeItemOutput

    @staticmethod
    def get_charge_item_definition(charge_item_definition):
        from care.emr.models.charge_item_definition import ChargeItemDefinition

        return (
            ChargeItemDefinition.objects.filter(external_id=charge_item_definition)
            .select_related("facility")
            .first()
        )

    def encounter_for(self):
        return self.context

    def evaluate(self):
        from care.emr.locks.billing import AccountLock
        from care.emr.resources.account.sync_items import sync_account_items
        from care.emr.resources.charge_item.apply_charge_item_definition import (
            apply_charge_item_definition,
        )

        charge_item_def = self.get_charge_item_definition(
            self.inputs.get("charge_item_definition")
        )
        if not charge_item_def:
            return {
                "performed": False,
                "message": "Charge item definition no longer exists",
            }
        encounter = self.encounter_for()
        if encounter is None:
            return {
                "performed": False,
                "message": "This form is not attached to an encounter",
            }
        facility = encounter.facility
        if charge_item_def.facility_id != facility.id:
            return {
                "performed": False,
                "message": "Charge item definition does not belong to the encounter's facility",
            }
        if not AuthorizationController.call(
            "can_create_charge_item_in_facility", self.user, facility
        ):
            return {
                "performed": False,
                "message": "You are not allowed to create charge items in this facility",
            }
        quantity = Decimal(str(self.inputs.get("quantity") or 1))
        charge_item = apply_charge_item_definition(
            charge_item_definition=charge_item_def,
            patient=encounter.patient,
            facility=facility,
            encounter=encounter,
            quantity=quantity,
        )
        charge_item.created_by = self.user
        charge_item.updated_by = self.user
        account = charge_item.account
        with AccountLock(account):
            charge_item.save()
            account.refresh_from_db()
            sync_account_items(account)
            account.save()
        return {
            "performed": True,
            "charge_item": str(charge_item.external_id),
            "quantity": Decimal(str(charge_item.quantity)),
            "message": f"Charge item \u201c{charge_item_def.title}\u201d applied",
        }

    @classmethod
    def authorize(cls, request, user, params: dict) -> bool:
        try:
            inputs = ApplyChargeItemDefinitionInput.model_validate(params)
        except PydanticValidationError as e:
            raise ValidationError(e.errors(include_url=False)) from e
        charge_item_def = cls.get_charge_item_definition(inputs.charge_item_definition)
        if not charge_item_def:
            raise ValidationError("The chosen charge item definition does not exist")
        if not AuthorizationController.call(
            "can_create_charge_item_in_facility", user, charge_item_def.facility
        ):
            err = f"You are not allowed to apply charge item \u201c{charge_item_def.title}\u201d"
            raise ValidationError(err)
        return True


class EncounterChargeItemDefinitionInstruction(
    BaseApplyChargeItemDefinitionInstruction
):
    slug = "encounter_apply_charge_item_definition"
    context = EncounterContext


class EncounterQuestionnaireChargeItemDefinitionInstruction(
    BaseApplyChargeItemDefinitionInstruction
):
    slug = "encounter_questionnaire_apply_charge_item_definition"
    context = EncounterQuestionnaireContext

    def encounter_for(self):
        return resolve_encounter(self.context)


ActionInstructionRegistry.register(EncounterChargeItemDefinitionInstruction)
ActionInstructionRegistry.register(
    EncounterQuestionnaireChargeItemDefinitionInstruction
)

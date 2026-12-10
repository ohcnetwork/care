from unittest.mock import patch

from django.test import SimpleTestCase
from pydantic import BaseModel, ValidationError

from care.emr.utils.valueset_coding_type import (
    OTHER_CODE,
    OTHER_CODE_SYSTEM,
    ValueSetBoundCoding,
)

TEST_VALUESET_SLUG = "test-valueset-coding-type"


class BoundCodingModel(BaseModel):
    code: ValueSetBoundCoding[TEST_VALUESET_SLUG]


def reject_code(field, slug, code):
    err = "Code does not exist in the valueset"
    raise ValueError(err)


@patch(
    "care.emr.utils.valueset_coding_type.validate_valueset",
    side_effect=reject_code,
)
class TestValueSetBoundCodingOtherCode(SimpleTestCase):
    def test_other_code_with_display_skips_valueset_lookup(self, validator):
        code = {
            "system": OTHER_CODE_SYSTEM,
            "code": OTHER_CODE,
            "display": "Heaviness in chest on climbing stairs",
        }
        model = BoundCodingModel.model_validate({"code": code})
        self.assertEqual(model.code.model_dump(exclude_none=True), code)
        validator.assert_not_called()

    def test_other_code_without_display_is_rejected(self, validator):
        for display in (None, "", "   "):
            with self.subTest(display=display), self.assertRaises(ValidationError):
                BoundCodingModel.model_validate(
                    {
                        "code": {
                            "system": OTHER_CODE_SYSTEM,
                            "code": OTHER_CODE,
                            "display": display,
                        }
                    }
                )
        validator.assert_not_called()

    def test_other_code_in_another_system_is_looked_up(self, validator):
        with self.assertRaises(ValidationError):
            BoundCodingModel.model_validate(
                {
                    "code": {
                        "system": "http://snomed.info/sct",
                        "code": OTHER_CODE,
                        "display": "Something else",
                    }
                }
            )
        validator.assert_called_once()

    def test_code_not_in_valueset_is_rejected(self, validator):
        with self.assertRaises(ValidationError):
            BoundCodingModel.model_validate(
                {
                    "code": {
                        "system": "http://snomed.info/sct",
                        "code": "22253000",
                        "display": "Pain",
                    }
                }
            )
        validator.assert_called_once()

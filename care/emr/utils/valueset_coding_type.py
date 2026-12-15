from pydantic_core import CoreSchema, core_schema

from care.emr.registries.care_valueset.care_valueset import validate_valueset
from care.emr.resources.common import Coding


class ValueSetBoundCoding:
    """
    A coding that must be in a valueset: ValueSetBoundCoding[slug].

    ValueSetBoundCoding[first, second] takes a coding from any of the
    valuesets, tried in order.
    """

    @classmethod
    def __class_getitem__(cls, slugs: str | tuple[str, ...]) -> type:
        if isinstance(slugs, str):
            slugs = (slugs,)

        class BoundCoding(Coding):
            @classmethod
            def __get_pydantic_core_schema__(cls, source_type, handler) -> CoreSchema:
                return core_schema.no_info_after_validator_function(
                    function=cls.validate_input,
                    schema=handler(source_type),
                    ref="|".join(slugs),
                )

            @classmethod
            def validate_input(cls, v):
                if isinstance(v, dict):
                    v = Coding.model_validate(v)
                if v.system == "http://ohc.network/codes" and v.code == "other":
                    return v
                for slug in slugs[:-1]:
                    try:
                        return validate_valueset("code", slug, v)
                    except ValueError:
                        continue
                return validate_valueset("code", slugs[-1], v)

        return BoundCoding

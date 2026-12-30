from typing import Annotated, ClassVar
from uuid import UUID

from pydantic import BaseModel, RootModel, StringConstraints
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.resources.base import EMRResource
from care.users.models import UserPasskey

PasskeyName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class PasskeyStatusResponse(BaseModel):
    enabled: bool


class PasskeyOptionsResponse(BaseModel):
    challenge_id: UUID
    options: dict


class PasskeyVerifyRequest(BaseModel):
    challenge_id: UUID
    credential: dict


class PasskeyRegisterRequest(PasskeyVerifyRequest):
    name: PasskeyName
    allow_passwordless: bool | MISSING = MISSING


class PasskeyPasswordRequest(BaseModel):
    password: str
    code: str = ""


class PasskeyReauthRequest(RootModel[PasskeyVerifyRequest | PasskeyPasswordRequest]):
    pass


class PasskeySettingsRequest(BaseModel):
    allow_passwordless: bool
    reauth: PasskeyReauthRequest


class PasskeyRenameRequest(BaseModel):
    name: PasskeyName


class PasskeyReadSpec(EMRResource):
    __model__ = UserPasskey
    meta: ClassVar[dict] = {}

    id: UUID
    name: str

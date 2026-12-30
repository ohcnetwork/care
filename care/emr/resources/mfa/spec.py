from enum import Enum
from uuid import UUID

from pydantic import BaseModel, RootModel, model_validator
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.resources.passkey.spec import PasskeyVerifyRequest


class TOTPSetupResponse(BaseModel):
    uri: str
    secret_key: str


class TOTPVerifyRequest(BaseModel):
    code: str
    passkey: PasskeyVerifyRequest | MISSING = MISSING


class TOTPVerifyResponse(BaseModel):
    backup_codes: list[str]


class PasswordVerifyRequest(BaseModel):
    password: str


class TOTPDisableRequest(PasswordVerifyRequest):
    passkey: PasskeyVerifyRequest | MISSING = MISSING


class LoginMethod(str, Enum):
    totp = "totp"
    backup = "backup"
    passkey = "passkey"


class MFATokenRequest(BaseModel):
    temp_token: str


class MFALoginRequest(MFATokenRequest):
    method: LoginMethod
    code: str | MISSING = MISSING
    challenge_id: UUID | MISSING = MISSING
    credential: dict | MISSING = MISSING

    @model_validator(mode="after")
    def validate_proof(self):
        if self.method == LoginMethod.passkey:
            if self.challenge_id is MISSING or self.credential is MISSING:
                raise ValueError("Passkey response is required")
        elif self.code is MISSING:
            raise ValueError("Code is required")
        return self


class MFALoginResponse(BaseModel):
    access: str
    refresh: str


class MFARequiredResponse(MFATokenRequest):
    methods: list[LoginMethod]


class LoginResponse(RootModel[MFALoginResponse | MFARequiredResponse]):
    pass

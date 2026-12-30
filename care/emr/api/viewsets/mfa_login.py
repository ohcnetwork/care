from django.contrib.auth.hashers import check_password
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from pyotp import TOTP
from rest_framework.decorators import action
from rest_framework.exceptions import Throttled, ValidationError

from care.emr.api.viewsets.base import EMRBaseViewSet
from care.emr.resources.mfa.spec import (
    LoginMethod,
    MFALoginRequest,
    MFALoginResponse,
    MFATokenRequest,
)
from care.emr.resources.passkey.spec import PasskeyOptionsResponse
from care.emr.utils.mfa import (
    check_mfa_ip_rate_limit,
    check_mfa_user_rate_limit,
    create_auth_response,
    validate_auth_request,
    validate_temp_token,
)
from care.emr.utils.passkey import (
    authentication_options,
    mfa_scope,
    read_assertion,
    verify_assertion,
)
from care.users.locks import lock_user_auth
from config.ratelimit import ratelimit


class MFALoginViewSet(EMRBaseViewSet):
    @extend_schema(
        request=MFATokenRequest,
        responses={200: PasskeyOptionsResponse},
    )
    @action(
        detail=False,
        methods=["POST"],
        url_path="passkey/options",
        permission_classes=[],
        authentication_classes=[],
    )
    def passkey_options(self, request):
        if ratelimit(request, "passkey-mfa-options", ["ip"]):
            raise Throttled
        request_data = validate_auth_request(MFATokenRequest, request.data)
        user = validate_temp_token(request_data.temp_token)
        if ratelimit(request, "passkey-mfa-options", [str(user.external_id)]):
            raise Throttled
        if not user.is_passkey_enabled():
            raise ValidationError("Passkey MFA is not enabled")
        return authentication_options(mfa_scope(request_data.temp_token), user)

    @extend_schema(
        description="Complete password login with a passkey, TOTP or backup code",
        request=MFALoginRequest,
        responses={200: MFALoginResponse},
    )
    @action(
        detail=False,
        methods=["POST"],
        permission_classes=[],
        authentication_classes=[],
    )
    def login(self, request):
        check_mfa_ip_rate_limit(request)
        request_data = validate_auth_request(MFALoginRequest, request.data)

        user = validate_temp_token(request_data.temp_token)
        check_mfa_user_rate_limit(request, str(user.external_id))

        with lock_user_auth(user.external_id):
            # A reset may have committed since the preliminary validation.
            user = validate_temp_token(request_data.temp_token)
            if request_data.method == LoginMethod.passkey:
                if not user.is_passkey_enabled():
                    raise ValidationError("Passkey MFA is not enabled")
                credential, challenge = read_assertion(
                    request_data, mfa_scope(request_data.temp_token)
                )
                passkey = verify_assertion(user, credential, challenge)
                return create_auth_response(user, passkey)

            if not user.is_totp_enabled():
                raise ValidationError("MFA is not enabled")

            if request_data.method == LoginMethod.totp:
                return self._handle_totp_login(user, request_data.code)
            if request_data.method == LoginMethod.backup:
                return self._handle_backup_login(user, request_data.code)

        raise ValidationError("Invalid login method")

    @staticmethod
    def _handle_totp_login(user, code):
        totp = TOTP(user.totp_secret)
        if totp.verify(code, valid_window=1):
            return create_auth_response(user)
        raise ValidationError("Invalid TOTP code")

    @staticmethod
    def _handle_backup_login(user, code):
        mfa_settings = user.mfa_settings or {}
        backup_codes = mfa_settings.get("totp", {}).get("backup_codes", [])

        matching_code = next(
            (
                code_entry
                for code_entry in backup_codes
                if not code_entry["used"] and check_password(code, code_entry["code"])
            ),
            None,
        )

        if not matching_code:
            raise ValidationError("Invalid or already used backup code")

        matching_code.update({"used": True, "used_at": timezone.now().isoformat()})
        user.mfa_settings = mfa_settings
        user.save(update_fields=["mfa_settings"])

        return create_auth_response(user)

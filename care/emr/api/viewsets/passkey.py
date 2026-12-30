from contextlib import contextmanager
from functools import partial
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from pydantic.experimental.missing_sentinel import MISSING
from pyotp import TOTP
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError
from rest_framework.response import Response

from care.emr.api.viewsets.base import EMRBaseViewSet, EMRListMixin
from care.emr.resources.mfa.spec import MFALoginResponse
from care.emr.resources.passkey.spec import (
    PasskeyOptionsResponse,
    PasskeyReadSpec,
    PasskeyReauthRequest,
    PasskeyRegisterRequest,
    PasskeyRenameRequest,
    PasskeySettingsRequest,
    PasskeyStatusResponse,
    PasskeyVerifyRequest,
)
from care.emr.tasks.passkey import send_passkey_changed_email
from care.emr.utils.mfa import (
    create_auth_response,
    lock_authenticated_user,
    validate_auth_request,
    verify_password,
)
from care.emr.utils.passkey import (
    INVALID_PASSKEY,
    authentication_options,
    check_passkey_access,
    read_assertion,
    register_passkey,
    registration_options,
    verify_assertion,
    verify_passkey_reauthentication,
)
from care.users.locks import lock_user_auth
from care.users.models import User, UserPasskey
from config.ratelimit import ratelimit


class PasskeyViewSet(EMRListMixin, EMRBaseViewSet):
    database_model = UserPasskey
    pydantic_read_model = PasskeyReadSpec

    def check_permissions(self, request):
        if self.action != "status" and not settings.WEBAUTHN_ENABLED:
            raise Http404
        super().check_permissions(request)
        if request.user.is_authenticated:
            check_passkey_access(request.user)

    @extend_schema(responses={200: PasskeyStatusResponse})
    @action(detail=False, permission_classes=[], authentication_classes=[])
    def status(self, request):
        return Response({"enabled": settings.WEBAUTHN_ENABLED})

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(user=self.request.user)
            .only("external_id", "name")
        )

    @staticmethod
    @contextmanager
    def _lock_user(request):
        with lock_authenticated_user(request) as user:
            check_passkey_access(user)
            yield user

    @staticmethod
    def _reauthenticate(request, user, proof):
        if ratelimit(request, "passkey-manage", [str(user.external_id)]):
            raise Throttled
        if isinstance(proof, PasskeyVerifyRequest):
            verify_passkey_reauthentication(user, proof)
            return

        verify_password(user, proof.password)
        if user.is_totp_enabled():
            try:
                valid = (
                    user.totp_secret
                    and proof.code
                    and TOTP(user.totp_secret).verify(proof.code, valid_window=1)
                )
            except (ValueError, TypeError):
                valid = False
            if not valid:
                raise ValidationError("Invalid TOTP code")
        elif user.is_passkey_enabled():
            raise PermissionDenied("Verify an existing passkey to continue")

    @extend_schema(request=None, responses={200: PasskeyOptionsResponse})
    @action(detail=False, methods=["POST"], url_path="reauthenticate/options")
    def reauthenticate_options(self, request):
        user = request.user
        if ratelimit(request, "passkey-reauth-options", [str(user.external_id)]):
            raise Throttled
        return authentication_options(f"reauth:{user.external_id}", user)

    @extend_schema(
        request=PasskeyReauthRequest, responses={200: PasskeyOptionsResponse}
    )
    @action(detail=False, methods=["POST"], url_path="register/options")
    def register_options(self, request):
        proof = validate_auth_request(PasskeyReauthRequest, request.data).root
        with self._lock_user(request) as user:
            self._reauthenticate(request, user, proof)
            return registration_options(user)

    @staticmethod
    def _passkeys_changed(user, passkey, *, added, allow_passwordless=MISSING):
        # Check revoked sessions against the user already loaded for JWT authentication.
        ids = [
            str(value) for value in user.passkeys.values_list("external_id", flat=True)
        ]
        if ids:
            if allow_passwordless is MISSING:
                allow_passwordless = user.allows_passwordless_login()
            user.mfa_settings["passkey"] = {
                "ids": ids,
                "allow_passwordless": allow_passwordless,
            }
        else:
            user.mfa_settings.pop("passkey", None)
        user.save(update_fields=["mfa_settings"])
        transaction.on_commit(
            partial(
                send_passkey_changed_email.delay,
                user.email,
                user.username,
                passkey.name,
                added=added,
            ),
            robust=True,
        )

    @extend_schema(request=PasskeyRegisterRequest, responses={200: PasskeyReadSpec})
    @action(detail=False, methods=["POST"], url_path="register/verify")
    def register_verify(self, request):
        request_data = validate_auth_request(PasskeyRegisterRequest, request.data)
        with self._lock_user(request) as user:
            passkey = register_passkey(user, request_data)
            self._passkeys_changed(
                user,
                passkey,
                added=True,
                allow_passwordless=request_data.allow_passwordless,
            )
        return Response(self.serialize_list(passkey))

    @extend_schema(request=PasskeyRenameRequest, responses={200: PasskeyReadSpec})
    def partial_update(self, request, external_id):
        request_data = PasskeyRenameRequest.model_validate(request.data)
        with self._lock_user(request):
            passkey = self.get_object()
            passkey.name = request_data.name
            passkey.save(update_fields=["name"])
        return Response(self.serialize_list(passkey))

    @extend_schema(request=PasskeyReauthRequest, responses={200: dict})
    @action(detail=True, methods=["POST"])
    def revoke(self, request, external_id):
        proof = validate_auth_request(PasskeyReauthRequest, request.data).root
        with self._lock_user(request) as user:
            passkey = self.get_object()
            self._reauthenticate(request, user, proof)
            passkey.delete()
            self._passkeys_changed(user, passkey, added=False)
        return Response({})

    @extend_schema(request=PasskeySettingsRequest, responses={200: dict})
    @action(detail=False, methods=["POST"], url_path="settings")
    def update_settings(self, request):
        request_data = validate_auth_request(PasskeySettingsRequest, request.data)
        with self._lock_user(request) as user:
            if not user.is_passkey_enabled():
                raise ValidationError("No passkeys registered")
            self._reauthenticate(request, user, request_data.reauth.root)
            user.mfa_settings["passkey"]["allow_passwordless"] = (
                request_data.allow_passwordless
            )
            user.save(update_fields=["mfa_settings"])
        return Response({})

    @extend_schema(request=None, responses={200: PasskeyOptionsResponse})
    @action(
        detail=False,
        methods=["POST"],
        url_path="login/options",
        permission_classes=[],
        authentication_classes=[],
    )
    def login_options(self, request):
        if ratelimit(request, "passkey-options", ["ip"]):
            raise Throttled
        return authentication_options("login")

    @extend_schema(request=PasskeyVerifyRequest, responses={200: MFALoginResponse})
    @action(
        detail=False,
        methods=["POST"],
        url_path="login/verify",
        permission_classes=[],
        authentication_classes=[],
    )
    def login_verify(self, request):
        if ratelimit(request, "passkey-login", ["ip"]):
            raise Throttled
        request_data = validate_auth_request(PasskeyVerifyRequest, request.data)
        credential, challenge = read_assertion(request_data, "login")
        handle = credential.response.user_handle
        try:
            user_handle = UUID(bytes=handle)
        except (TypeError, ValueError) as e:
            raise ValidationError(INVALID_PASSKEY) from e

        users = User.objects.filter(
            passkey_user_handle=user_handle,
            is_active=True,
            is_service_account=False,
        )
        user_id = users.values_list("external_id", flat=True).first()
        if not user_id:
            raise ValidationError(INVALID_PASSKEY)
        if ratelimit(request, "passkey-login", [str(user_id)]):
            raise Throttled
        with lock_user_auth(user_id):
            user = users.filter(external_id=user_id).first()
            if not user or not user.allows_passwordless_login():
                raise ValidationError(INVALID_PASSKEY)
            passkey = verify_assertion(user, credential, challenge)
            return create_auth_response(user, passkey)

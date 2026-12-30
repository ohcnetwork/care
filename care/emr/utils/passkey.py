from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import salted_hmac
from django_redis import get_redis_connection
from redis.exceptions import RedisError
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    decode_credential_public_key,
    decoded_public_key_to_cryptography,
    options_to_json_dict,
    parse_authentication_credential_json,
    parse_client_data_json,
    parse_registration_credential_json,
)
from webauthn.helpers.cose import COSEKTY, COSEAlgorithmIdentifier
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from care.users.locks import UserAuthLockUnavailable
from care.users.models import User, UserPasskey
from care.utils.time_util import care_now

CHALLENGE_TIMEOUT = 300
INVALID_PASSKEY = "Invalid or expired passkey response"

# WebAuthn offers these in preference order. Keep CARE's existing fallbacks.
KEY_TYPE_BY_ALGORITHM = {
    COSEAlgorithmIdentifier.ML_DSA_65: COSEKTY.ML_DSA,
    COSEAlgorithmIdentifier.ML_DSA_44: COSEKTY.ML_DSA,
    COSEAlgorithmIdentifier.ML_DSA_87: COSEKTY.ML_DSA,
    COSEAlgorithmIdentifier.ECDSA_SHA_256: COSEKTY.EC2,
    COSEAlgorithmIdentifier.EDDSA: COSEKTY.OKP,
    COSEAlgorithmIdentifier.ECDSA_SHA_512: COSEKTY.EC2,
    COSEAlgorithmIdentifier.RSASSA_PSS_SHA_256: COSEKTY.RSA,
    COSEAlgorithmIdentifier.RSASSA_PSS_SHA_384: COSEKTY.RSA,
    COSEAlgorithmIdentifier.RSASSA_PSS_SHA_512: COSEKTY.RSA,
    COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256: COSEKTY.RSA,
    COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_384: COSEKTY.RSA,
    COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_512: COSEKTY.RSA,
}
SUPPORTED_PUB_KEY_ALGS = list(KEY_TYPE_BY_ALGORITHM)


def check_passkey_access(user: User):
    if (
        not settings.WEBAUTHN_ENABLED
        or not user.is_active
        or user.deleted
        or user.is_service_account
    ):
        raise PermissionDenied("Passkeys are unavailable for this account")


def registration_scope(user: User):
    # Invalidate unfinished enrollment if the password or MFA configuration changes.
    state = salted_hmac(
        "passkey-registration",
        f"{user.external_id}:{user.password}:{user.totp_secret}:"
        f"{user.is_totp_enabled()}:{user.mfa_settings.get('passkey')}",
    )
    return f"register:{state.hexdigest()}"


def mfa_scope(temp_token: str):
    return "mfa:" + salted_hmac("passkey-mfa", temp_token).hexdigest()


def _options_response(options, scope):
    challenge_id = uuid4()
    key = cache.make_key(f"passkey:{scope}:{challenge_id}")
    try:
        get_redis_connection().set(key, options.challenge, ex=CHALLENGE_TIMEOUT)
    except RedisError as e:
        raise UserAuthLockUnavailable from e
    return Response(
        {"challenge_id": str(challenge_id), "options": options_to_json_dict(options)}
    )


def _consume_challenge(scope, challenge_id):
    key = cache.make_key(f"passkey:{scope}:{challenge_id}")
    try:
        challenge = get_redis_connection().getdel(key)
    except RedisError as e:
        raise UserAuthLockUnavailable from e
    if not challenge:
        raise ValidationError(INVALID_PASSKEY)
    return challenge


def _credential_descriptors(user):
    return [
        PublicKeyCredentialDescriptor(
            id=bytes(credential_id),
            transports=[AuthenticatorTransport(value) for value in transports],
        )
        for credential_id, transports in user.passkeys.values_list(
            "credential_id", "transports"
        )
    ]


def registration_options(user: User):
    if not user.passkey_user_handle:
        user.passkey_user_handle = uuid4()
        user.save(update_fields=["passkey_user_handle"])

    options = generate_registration_options(
        rp_id=settings.WEBAUTHN_RP_ID,
        rp_name=settings.WEBAUTHN_RP_NAME,
        user_id=user.passkey_user_handle.bytes,
        user_name=user.username,
        user_display_name=user.full_name,
        supported_pub_key_algs=SUPPORTED_PUB_KEY_ALGS,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=_credential_descriptors(user),
    )
    return _options_response(options, registration_scope(user))


def register_passkey(user: User, request_data):
    challenge = _consume_challenge(registration_scope(user), request_data.challenge_id)
    try:
        credential = parse_registration_credential_json(request_data.credential)
        verification = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=settings.WEBAUTHN_RP_ID,
            expected_origin=settings.WEBAUTHN_ALLOWED_ORIGINS,
            require_user_verification=True,
            supported_pub_key_algs=SUPPORTED_PUB_KEY_ALGS,
        )
        if (
            parse_client_data_json(credential.response.client_data_json).cross_origin
            or verification.credential_id != credential.raw_id
            or len(credential.raw_id) > UserPasskey.MAX_CREDENTIAL_ID_LENGTH
        ):
            raise ValidationError(INVALID_PASSKEY)
        # With "none" attestation the library only decodes the key at enrollment.
        public_key = decode_credential_public_key(verification.credential_public_key)
        if public_key.kty != KEY_TYPE_BY_ALGORITHM[public_key.alg]:
            raise ValidationError(INVALID_PASSKEY)
        decoded_public_key_to_cryptography(public_key)
    except (WebAuthnException, ValueError, TypeError, KeyError, IndexError) as e:
        raise ValidationError(INVALID_PASSKEY) from e

    passkey, created = UserPasskey.objects.get_or_create(
        credential_id=verification.credential_id,
        defaults={
            "user": user,
            "name": request_data.name,
            "public_key": verification.credential_public_key,
            "sign_count": verification.sign_count,
            "transports": list(dict.fromkeys(credential.response.transports or [])),
            "device_type": verification.credential_device_type.value,
            "backed_up": verification.credential_backed_up,
        },
    )
    if not created:
        raise ValidationError("Passkey already registered")
    return passkey


def authentication_options(scope, user=None):
    allowed = []
    if user:
        check_passkey_access(user)
        allowed = _credential_descriptors(user)
        if not allowed:
            raise ValidationError("No passkeys registered")

    options = generate_authentication_options(
        rp_id=settings.WEBAUTHN_RP_ID,
        user_verification=UserVerificationRequirement.REQUIRED,
        allow_credentials=allowed,
    )
    return _options_response(options, scope)


def read_assertion(request_data, scope):
    challenge = _consume_challenge(scope, request_data.challenge_id)
    try:
        credential = parse_authentication_credential_json(request_data.credential)
    except (WebAuthnException, ValueError) as e:
        raise ValidationError(INVALID_PASSKEY) from e
    return credential, challenge


def verify_passkey_reauthentication(user: User, proof):
    credential, challenge = read_assertion(proof, f"reauth:{user.external_id}")
    verify_assertion(user, credential, challenge)


def verify_assertion(user: User, credential, challenge):
    check_passkey_access(user)
    handle = credential.response.user_handle
    if not user.passkey_user_handle or (
        handle is not None and handle != user.passkey_user_handle.bytes
    ):
        raise ValidationError(INVALID_PASSKEY)

    passkey = user.passkeys.filter(credential_id=credential.raw_id).first()
    if not passkey:
        raise ValidationError(INVALID_PASSKEY)
    try:
        verification = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=settings.WEBAUTHN_RP_ID,
            expected_origin=settings.WEBAUTHN_ALLOWED_ORIGINS,
            credential_public_key=bytes(passkey.public_key),
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
        if (
            parse_client_data_json(credential.response.client_data_json).cross_origin
            or verification.credential_device_type.value != passkey.device_type
        ):
            raise ValidationError(INVALID_PASSKEY)
    except (WebAuthnException, ValueError, TypeError) as e:
        raise ValidationError(INVALID_PASSKEY) from e

    passkey.sign_count = verification.new_sign_count
    passkey.backed_up = verification.credential_backed_up
    passkey.last_used = care_now()
    passkey.save(update_fields=["sign_count", "backed_up", "last_used"])
    return passkey

import logging
from contextlib import contextmanager

from pydantic import ValidationError as PydanticValidationError
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import (
    AuthenticationFailed,
    InvalidToken,
    TokenError,
)
from rest_framework_simplejwt.tokens import RefreshToken

from care.users.locks import lock_user_auth
from care.users.models import User, UserPasskey
from care.utils.time_util import care_now
from config.authentication import CustomJWTAuthentication
from config.ratelimit import ratelimit

logger = logging.getLogger(__name__)


def validate_auth_request(spec, data):
    # The default Pydantic error response includes input values such as passwords.
    try:
        return spec.model_validate(data)
    except PydanticValidationError as e:
        raise ValidationError("Invalid authentication request") from e


@contextmanager
def lock_authenticated_user(request):
    with lock_user_auth(request.user.external_id):
        request.user.refresh_from_db()
        yield request.user


def validate_temp_token(temp_token: str) -> User:
    """Validate a temporary token against the current user and password."""
    try:
        token = RefreshToken(temp_token)

        if not token.get("temp_token"):
            raise InvalidToken({"detail": "Invalid token type"})

        # A password reset must also invalidate an unfinished MFA login.
        return CustomJWTAuthentication().get_user(token)
    except TokenError as e:
        raise InvalidToken({"detail": "Temp token is invalid or expired"}) from e
    except AuthenticationFailed:
        raise
    except Exception as e:
        logger.error("Unexpected error during token validation: %s", e)
        raise InvalidToken({"detail": "Invalid token"}) from None


def check_mfa_ip_rate_limit(request):
    """Check IP-based rate limit"""
    if ratelimit(request, "mfa-login", ["ip"]):
        raise Throttled(detail="Too Many Requests. Please try again later.")


def check_mfa_user_rate_limit(request, user_id: str):
    """Check user-based rate limit"""
    if ratelimit(request, "mfa-login", [user_id]):
        raise Throttled(detail="Too Many Requests. Please try again later.")


def issue_token_pair(user: User, passkey: UserPasskey | None = None) -> dict[str, str]:
    refresh = RefreshToken.for_user(user)
    if passkey:
        refresh["passkey_id"] = str(passkey.external_id)
    User.objects.filter(pk=user.pk).update(last_login=care_now())
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def create_auth_response(user: User, passkey: UserPasskey | None = None) -> Response:
    return Response(issue_token_pair(user, passkey))


def verify_password(user: User, password: str):
    """Verify user password"""
    if not user.check_password(password):
        raise AuthenticationFailed

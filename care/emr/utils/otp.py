from rest_framework.response import Response


def otp_error_response(message: str) -> Response:
    # Raising errors without triggering transaction rollback
    return Response(
        {"errors": [{"type": "validation_error", "msg": {"otp": message}}]},
        status=400,
    )

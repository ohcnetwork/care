import json
import secrets
from hashlib import sha256
from unittest.mock import patch

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, mldsa
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django_redis import get_redis_connection
from pyotp import TOTP, random_base32
from redis.exceptions import RedisError
from webauthn.helpers import bytes_to_base64url

from care.users.models import UserPasskey
from care.utils.tests.base import CareAPITestBase

RP_ID = "care.example.org"
ORIGIN = f"https://{RP_ID}"
USER_PRESENT = 0x01
USER_VERIFIED = 0x04
ATTESTED_CREDENTIAL_DATA = 0x40
ML_DSA_PRIVATE_KEYS = {
    -48: mldsa.MLDSA44PrivateKey,
    -49: mldsa.MLDSA65PrivateKey,
    -50: mldsa.MLDSA87PrivateKey,
}


@override_settings(
    WEBAUTHN_ENABLED=True,
    WEBAUTHN_RP_ID=RP_ID,
    WEBAUTHN_ALLOWED_ORIGINS=[ORIGIN],
)
class TestPasskeyViewSet(CareAPITestBase):
    password = "TestPassword123!"

    def setUp(self):
        self.user = self.create_user_with_password(self.password)
        self.client.force_authenticate(user=self.user)
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        point = self.private_key.public_key().public_numbers()
        self.public_key = {
            1: 2,
            3: -7,
            -1: 1,
            -2: point.x.to_bytes(32),
            -3: point.y.to_bytes(32),
        }
        self.credential_id = secrets.token_bytes(32)

    def _use_ml_dsa(self, algorithm):
        self.private_key = ML_DSA_PRIVATE_KEYS[algorithm].generate()
        self.public_key = {
            1: 7,
            3: algorithm,
            -1: self.private_key.public_key().public_bytes_raw(),
        }

    def _post(self, action, data, *, base="auth/passkey"):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f"/api/v1/{base}/{action}/", data, format="json")

    def _credential(self, client_data, **response):
        credential_id = bytes_to_base64url(self.credential_id)
        return {
            "id": credential_id,
            "rawId": credential_id,
            "type": "public-key",
            "response": {"clientDataJSON": bytes_to_base64url(client_data), **response},
        }

    def _registration_request(self, flags=USER_PRESENT | USER_VERIFIED, proof=None):
        data = proof or {"password": self.password}
        if not proof and self.user.is_totp_enabled():
            data["code"] = TOTP(self.user.totp_secret).now()
        response = self._post("register/options", data)
        self.assertEqual(response.status_code, 200, response.data)
        options = response.data["options"]
        self.user_handle = options["user"]["id"]
        self.assertEqual(options["rp"]["id"], RP_ID)
        self.assertEqual(options["authenticatorSelection"]["residentKey"], "required")
        self.assertEqual(
            options["authenticatorSelection"]["userVerification"], "required"
        )
        client_data = json.dumps(
            {
                "type": "webauthn.create",
                "challenge": options["challenge"],
                "origin": ORIGIN,
            }
        ).encode()
        auth_data = (
            sha256(RP_ID.encode()).digest()
            + bytes([flags | ATTESTED_CREDENTIAL_DATA])
            + bytes(4)
            + bytes(16)
            + len(self.credential_id).to_bytes(2)
            + self.credential_id
            + cbor2.dumps(self.public_key)
        )
        attestation = cbor2.dumps({"fmt": "none", "authData": auth_data, "attStmt": {}})
        return {
            "challenge_id": response.data["challenge_id"],
            "credential": self._credential(
                client_data,
                attestationObject=bytes_to_base64url(attestation),
                transports=["internal"],
            ),
            "name": "Laptop",
        }

    def _register(self, *, allow_passwordless=True):
        data = self._registration_request()
        if allow_passwordless is not None:
            data["allow_passwordless"] = allow_passwordless
        response = self._post("register/verify", data)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), {"id", "name"})
        self.client.force_authenticate(user=None)
        return UserPasskey.objects.get(user=self.user, external_id=response.data["id"])

    def _register_with_totp(self):
        setup = self._post("setup", {"password": self.password}, base="mfa/totp")
        self.assertEqual(setup.status_code, 200)
        code = TOTP(setup.data["secret_key"]).now()
        response = self._post("verify", {"code": code}, base="mfa/totp")
        self.assertEqual(response.status_code, 200)
        self._register(allow_passwordless=False)
        self.assertTrue(self.user.mfa_settings["totp"]["backup_codes"])
        self.client.force_authenticate(user=self.user)

    def _assert_totp_disable_rejected(self, data, status):
        secret = self.user.totp_secret
        settings = self.user.mfa_settings
        response = self._post("disable", data, base="mfa/totp")
        self.assertEqual(response.status_code, status)
        self.user.refresh_from_db()
        self.assertEqual(self.user.totp_secret, secret)
        self.assertEqual(self.user.mfa_settings, settings)
        self.assertTrue(self.user.passkeys.exists())

    def _password_token(self):
        response = self._post(
            "login",
            {"username": self.user.username, "password": self.password},
            base="auth",
        )
        self.assertEqual(response.status_code, 200, response.data)
        methods = (
            ["totp", "backup", "passkey"]
            if self.user.is_totp_enabled()
            else ["passkey"]
        )
        self.assertEqual(response.data["methods"], methods)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        return response.data["temp_token"]

    def _mfa_login(self, temp_token, data):
        return self._post(
            "login",
            {"temp_token": temp_token, "method": "passkey", **data},
            base="mfa",
        )

    def _login_request(
        self,
        *,
        temp_token=None,
        reauthenticate=False,
        origin=ORIGIN,
        rp_id=RP_ID,
        flags=USER_PRESENT | USER_VERIFIED,
        counter=1,
        cross_origin=False,
    ):
        if temp_token:
            response = self._post(
                "passkey/options", {"temp_token": temp_token}, base="mfa"
            )
        elif reauthenticate:
            response = self._post("reauthenticate/options", {})
        else:
            response = self._post("login/options", {})
        self.assertEqual(response.status_code, 200, response.data)
        options = response.data["options"]
        self.assertEqual(options["rpId"], RP_ID)
        allowed_ids = [item["id"] for item in options.get("allowCredentials", [])]
        if temp_token or reauthenticate:
            self.assertIn(bytes_to_base64url(self.credential_id), allowed_ids)
        else:
            self.assertEqual(allowed_ids, [])
        self.assertEqual(options["userVerification"], "required")
        client_data = json.dumps(
            {
                "type": "webauthn.get",
                "challenge": options["challenge"],
                "origin": origin,
                "crossOrigin": cross_origin,
            }
        ).encode()
        auth_data = (
            sha256(rp_id.encode()).digest() + bytes([flags]) + counter.to_bytes(4)
        )
        signed_data = auth_data + sha256(client_data).digest()
        if isinstance(self.private_key, ec.EllipticCurvePrivateKey):
            signature = self.private_key.sign(signed_data, ec.ECDSA(hashes.SHA256()))
        else:
            signature = self.private_key.sign(signed_data)
        return {
            "challenge_id": response.data["challenge_id"],
            "credential": self._credential(
                client_data,
                authenticatorData=bytes_to_base64url(auth_data),
                signature=bytes_to_base64url(signature),
                userHandle=self.user_handle,
            ),
        }

    def test_registration_prefers_ml_dsa_and_retains_existing_algorithms(self):
        response = self._post("register/options", {"password": self.password})
        self.assertEqual(response.status_code, 200)
        parameters = response.data["options"]["pubKeyCredParams"]
        self.assertEqual(
            [parameter["alg"] for parameter in parameters],
            [-49, -48, -50, -7, -8, -36, -37, -38, -39, -257, -258, -259],
        )

    def test_register_and_login_without_username_or_password_with_ml_dsa(self):
        for algorithm in ML_DSA_PRIVATE_KEYS:
            with self.subTest(algorithm=algorithm):
                self.user = self.create_user_with_password(self.password)
                self.client.force_authenticate(user=self.user)
                self.credential_id = secrets.token_bytes(32)
                self._use_ml_dsa(algorithm)
                passkey = self._register()
                self.assertEqual(
                    cbor2.loads(bytes(passkey.public_key)), self.public_key
                )
                response = self._post("login/verify", self._login_request())
                self.assertEqual(response.status_code, 200, response.data)
                self.assertIn("access", response.data)
                self.assertIn("refresh", response.data)

    def test_password_login_with_ml_dsa_passkey_as_second_factor(self):
        self._use_ml_dsa(-49)
        self._register(allow_passwordless=False)
        token = self._password_token()
        response = self._mfa_login(token, self._login_request(temp_token=token))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_add_ml_dsa_passkey_and_continue_using_original_passkey(self):
        original = self._register()
        self.client.force_authenticate(user=self.user)
        proof = self._login_request(reauthenticate=True)
        original_key = self.private_key
        self.credential_id = secrets.token_bytes(32)
        self._use_ml_dsa(-49)
        response = self._post(
            "register/verify", self._registration_request(proof=proof)
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), {"id", "name"})

        self.client.force_authenticate(user=None)
        self.credential_id = bytes(original.credential_id)
        self.private_key = original_key
        response = self._post("login/verify", self._login_request(counter=2))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)

    def test_registration_rejects_ec_key_labeled_ml_dsa(self):
        self.public_key[3] = -49
        response = self._post("register/verify", self._registration_request())
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.user.passkeys.exists())

    def test_registration_rejects_unadvertised_algorithm(self):
        self.public_key[3] = -35
        response = self._post("register/verify", self._registration_request())
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.user.passkeys.exists())

    def test_registration_rejects_truncated_ml_dsa_public_key(self):
        self._use_ml_dsa(-49)
        self.public_key[-1] = self.public_key[-1][:-1]
        response = self._post("register/verify", self._registration_request())
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.user.passkeys.exists())

    def test_ml_dsa_login_rejects_signature_from_another_key(self):
        self._use_ml_dsa(-49)
        passkey = self._register()
        self.private_key = mldsa.MLDSA65PrivateKey.generate()
        response = self._post("login/verify", self._login_request())
        self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 0)
        self.assertIsNone(passkey.last_used)

    def test_register_and_login_without_username_or_password(self):
        passkey = self._register()
        self.assertEqual(passkey.name, "Laptop")
        self.assertEqual(bytes(passkey.credential_id), self.credential_id)
        self.assertIsNone(passkey.last_used)
        response = self._post("login/verify", self._login_request())
        self.assertEqual(response.status_code, 200, response.data)
        passkey.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(passkey.sign_count, 1)
        self.assertIsNotNone(passkey.last_used)
        self.assertIsNotNone(self.user.last_login)
        current = self.client.get(
            reverse("users-getcurrentuser"),
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}",
        )
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.data["username"], self.user.username)
        refreshed = self.client.post(
            reverse("token_refresh"),
            {"refresh": response.data["refresh"]},
            format="json",
        )
        self.assertEqual(refreshed.status_code, 200)
        self.assertIn("access", refreshed.data)

    def test_verified_passkey_completes_login_with_totp_enabled(self):
        self.user.totp_secret = random_base32()
        self.user.mfa_settings = {"totp": {"enabled": True}}
        self.user.save(update_fields=["totp_secret", "mfa_settings"])
        self._register()
        self._password_token()
        response = self._post("login/verify", self._login_request())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotIn("temp_token", response.data)

    def test_passwordless_login_is_disabled_by_default(self):
        passkey = self._register(allow_passwordless=None)
        response = self._post("login/verify", self._login_request())
        self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_password_login_requires_passkey_even_when_passwordless_is_enabled(self):
        self._register()
        token = self._password_token()
        response = self._mfa_login(token, self._login_request(temp_token=token))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_passkey_mfa_without_user_handle(self):
        passkey = self._register(allow_passwordless=False)
        token = self._password_token()
        data = self._login_request(temp_token=token)
        del data["credential"]["response"]["userHandle"]
        response = self._mfa_login(token, data)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 1)

    def test_passkey_mfa_with_another_temp_token_for_same_user(self):
        passkey = self._register()
        data = self._login_request(temp_token=self._password_token())
        response = self._mfa_login(self._password_token(), data)
        self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_passkey_mfa_with_another_users_credential(self):
        passkey = self._register()
        token = self._password_token()
        data = self._login_request(temp_token=token)
        del data["credential"]["response"]["userHandle"]
        passkey.user = self.create_user()
        passkey.save(update_fields=["user"])
        response = self._mfa_login(token, data)
        self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_mfa_and_passwordless_challenges_are_not_interchangeable(self):
        passkey = self._register()
        token = self._password_token()
        response = self._mfa_login(token, self._login_request())
        self.assertEqual(response.status_code, 400)
        response = self._post("login/verify", self._login_request(temp_token=token))
        self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_code_login_without_totp_when_passkey_is_registered(self):
        self._register()
        token = self._password_token()
        for method in ("totp", "backup"):
            with self.subTest(method=method):
                data = {"temp_token": token, "method": method, "code": "123456"}
                response = self._post("login", data, base="mfa")
                self.assertEqual(response.status_code, 400)

    def test_register_without_user_verification(self):
        response = self._post(
            "register/verify", self._registration_request(flags=USER_PRESENT)
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(UserPasskey.objects.exists())

    def test_register_with_another_users_challenge(self):
        data = self._registration_request()
        self.client.force_authenticate(user=self.create_user())
        response = self._post("register/verify", data)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(UserPasskey.objects.exists())

    def test_register_duplicate_credential_for_another_user(self):
        passkey = self._register()
        self.user = self.create_user_with_password(self.password)
        self.client.force_authenticate(user=self.user)
        response = self._post("register/verify", self._registration_request())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(UserPasskey.objects.get().user_id, passkey.user_id)

    def test_replay_login_with_zero_signature_counter(self):
        self._register()
        data = self._login_request(counter=0)
        self.assertEqual(self._post("login/verify", data).status_code, 200)
        self.assertEqual(self._post("login/verify", data).status_code, 400)

    def test_login_with_different_challenge(self):
        passkey = self._register()
        data = self._login_request()
        data["challenge_id"] = self._login_request()["challenge_id"]
        self.assertEqual(self._post("login/verify", data).status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_login_with_reused_nonzero_signature_counter(self):
        passkey = self._register()
        first = self._login_request(counter=2)
        self.assertEqual(self._post("login/verify", first).status_code, 200)
        second = self._login_request(counter=2)
        self.assertEqual(self._post("login/verify", second).status_code, 400)
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 2)

    def test_invalid_signature_consumes_challenge(self):
        passkey = self._register()
        data = self._login_request()
        assertion = data["credential"]["response"]
        signature = assertion["signature"]
        assertion["signature"] = bytes_to_base64url(b"invalid")
        self.assertEqual(self._post("login/verify", data).status_code, 400)
        assertion["signature"] = signature
        self.assertEqual(self._post("login/verify", data).status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_login_with_invalid_authenticator_response(self):
        passkey = self._register()
        for invalid in (
            {"origin": "https://other.example.org"},
            {"cross_origin": True},
            {"rp_id": "other.example.org"},
            {"flags": USER_PRESENT},
        ):
            with self.subTest(**invalid):
                response = self._post("login/verify", self._login_request(**invalid))
                self.assertEqual(response.status_code, 400)
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 0)
        self.assertIsNone(passkey.last_used)

    def test_login_with_missing_or_incorrect_user_handle(self):
        passkey = self._register()
        for handle in (None, bytes_to_base64url(secrets.token_bytes(16))):
            with self.subTest(handle=handle):
                data = self._login_request()
                data["credential"]["response"]["userHandle"] = handle
                self.assertEqual(self._post("login/verify", data).status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_login_with_malformed_credential(self):
        passkey = self._register()
        data = self._login_request()
        data["credential"]["response"]["clientDataJSON"] = "AA"
        self.assertEqual(self._post("login/verify", data).status_code, 400)
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_login_with_revoked_passkey(self):
        passkey = self._register()
        data = self._login_request()
        passkey.delete()
        self.assertEqual(self._post("login/verify", data).status_code, 400)

    def test_login_with_ineligible_user(self):
        passkey = self._register()
        for field, value in (
            ("is_active", False),
            ("is_service_account", True),
            ("deleted", True),
        ):
            with self.subTest(field=field):
                data = self._login_request()
                setattr(self.user, field, value)
                self.user.save(update_fields=[field])
                self.assertEqual(self._post("login/verify", data).status_code, 400)
                setattr(self.user, field, not value)
                self.user.save(update_fields=[field])
        passkey.refresh_from_db()
        self.assertIsNone(passkey.last_used)

    def test_passkey_status_is_public(self):
        self.client.force_authenticate(user=None)
        for enabled in (True, False):
            with self.subTest(enabled=enabled), self.settings(WEBAUTHN_ENABLED=enabled):
                response = self.client.get(reverse("passkey-status"))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, {"enabled": enabled})

    def test_management_requires_authentication(self):
        key = self._register()
        for action in (
            "register/options",
            "register/verify",
            "reauthenticate/options",
            "settings",
            f"{key.external_id}/revoke",
        ):
            with self.subTest(action=action):
                self.assertEqual(self._post(action, {}).status_code, 403)
        self.assertEqual(self.client.get(reverse("passkey-list")).status_code, 403)
        response = self.client.patch(
            reverse("passkey-detail", args=[key.external_id]), {"name": "Other"}
        )
        self.assertEqual(response.status_code, 403)
        key.refresh_from_db()
        self.assertEqual(key.name, "Laptop")

    def test_user_can_only_manage_their_own_passkeys(self):
        key = self._register()
        self.client.force_authenticate(user=self.create_super_user())
        response = self.client.get(reverse("passkey-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        url = reverse("passkey-detail", args=[key.external_id])
        self.assertEqual(self.client.patch(url, {"name": "Other"}).status_code, 404)
        response = self._post(f"{key.external_id}/revoke", {"password": self.password})
        self.assertEqual(response.status_code, 404)
        key.refresh_from_db()
        self.assertEqual(key.name, "Laptop")

    def test_rename_and_list_without_credential_data(self):
        key = self._register()
        self.client.force_authenticate(user=self.user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                reverse("passkey-detail", args=[key.external_id]),
                {"name": "  Phone  ", "user": str(self.create_user().external_id)},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        expected = {"id": str(key.external_id), "name": "Phone"}
        self.assertEqual(response.data, expected)
        key.refresh_from_db()
        self.assertEqual(key.name, "Phone")
        self.assertEqual(key.user_id, self.user.id)
        response = self.client.get(reverse("passkey-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [expected])

    def test_register_requires_current_password_and_configured_totp(self):
        response = self._post("register/options", {"password": "wrong"})
        self.assertEqual(response.status_code, 403)
        self.user.mfa_settings = {"totp": {"enabled": True}}
        self.user.totp_secret = random_base32()
        self.user.save(update_fields=["mfa_settings", "totp_secret"])
        for code in ("", "invalid"):
            response = self._post(
                "register/options", {"password": self.password, "code": code}
            )
            self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.passkey_user_handle)

    def test_registration_rejected_after_password_reset(self):
        data = self._registration_request()
        self.user.set_password("new password")
        self.user.save(update_fields=["password"])
        self.assertEqual(self._post("register/verify", data).status_code, 400)
        self.assertFalse(self.user.passkeys.exists())

    def test_management_rejects_service_account(self):
        self.user.is_service_account = True
        self.user.save(update_fields=["is_service_account"])
        self.assertEqual(self.client.get(reverse("passkey-list")).status_code, 403)
        response = self._post("register/options", {"password": self.password})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.user.passkeys.exists())

    def test_password_cannot_replace_a_registered_passkey(self):
        key = self._register()
        self.client.force_authenticate(user=self.user)
        for action in ("register/options", f"{key.external_id}/revoke"):
            response = self._post(action, {"password": self.password})
            self.assertEqual(response.status_code, 403)
        self.assertTrue(self.user.passkeys.filter(pk=key.pk).exists())

    def test_passwordless_setting_requires_reauthentication(self):
        self._register(allow_passwordless=False)
        self.client.force_authenticate(user=self.user)
        data = {"allow_passwordless": True, "reauth": {"password": self.password}}
        self.assertEqual(self._post("settings", data).status_code, 403)
        self.user.refresh_from_db()
        self.assertFalse(self.user.allows_passwordless_login())
        data["reauth"] = self._login_request(reauthenticate=True)
        self.assertEqual(self._post("settings", data).status_code, 200)
        response = self.client.get(reverse("users-getcurrentuser"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["passkey_enabled"])
        self.assertTrue(response.data["allow_passwordless"])
        self.assertFalse(response.data["totp_enabled"])
        self.client.force_authenticate(user=None)
        response = self._post("login/verify", self._login_request(counter=2))
        self.assertEqual(response.status_code, 200)

    def test_multiple_passkeys_and_revoke_last_passkey(self):
        first = self._register()
        self.client.force_authenticate(user=self.user)
        proof = self._login_request(reauthenticate=True)
        original_handle = self.user_handle
        self.credential_id = secrets.token_bytes(32)
        data = self._registration_request(proof=proof)
        self.assertEqual(self.user_handle, original_handle)
        response = self._post("register/verify", data)
        self.assertEqual(response.status_code, 200)
        second_id = response.data["id"]
        self.assertEqual(self.user.passkeys.count(), 2)
        proof = self._login_request(reauthenticate=True)
        response = self._post(f"{first.external_id}/revoke", proof)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.allows_passwordless_login())
        self.assertFalse(self.user.passkeys.filter(pk=first.pk).exists())
        proof = self._login_request(reauthenticate=True, counter=2)
        response = self._post(f"{second_id}/revoke", proof)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_mfa_enabled())
        self.assertFalse(self.user.allows_passwordless_login())
        self.assertFalse(self.user.passkeys.exists())

    def test_totp_cannot_be_enabled_without_existing_passkey_proof(self):
        self._register()
        self.client.force_authenticate(user=self.user)
        response = self._post("setup", {"password": self.password}, base="mfa/totp")
        self.assertEqual(response.status_code, 200)
        data = {"code": TOTP(response.data["secret_key"]).now()}
        self.assertEqual(self._post("verify", data, base="mfa/totp").status_code, 403)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_totp_enabled())
        data["passkey"] = self._login_request(reauthenticate=True)
        response = self._post("verify", data, base="mfa/totp")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_totp_enabled())
        self.assertTrue(self.user.is_passkey_enabled())

    def test_disable_totp_requires_current_password_and_existing_passkey(self):
        self._register_with_totp()
        data = {"password": self.password}
        self._assert_totp_disable_rejected(data, 403)
        data["passkey"] = self._login_request(reauthenticate=True, flags=USER_PRESENT)
        self._assert_totp_disable_rejected(data, 400)
        data["password"] = "wrong"
        data["passkey"] = self._login_request(reauthenticate=True)
        self._assert_totp_disable_rejected(data, 403)

    def test_disable_totp_preserves_backup_codes_when_webauthn_is_disabled(self):
        self._register_with_totp()
        proof = self._login_request(reauthenticate=True)
        with self.settings(WEBAUTHN_ENABLED=False):
            self._assert_totp_disable_rejected(
                {"password": self.password, "passkey": proof}, 403
            )

    def test_disable_totp_preserves_passkey_login(self):
        self._register_with_totp()
        data = {
            "password": self.password,
            "passkey": self._login_request(reauthenticate=True),
        }
        response = self._post("disable", data, base="mfa/totp")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_totp_enabled())
        self.assertIsNone(self.user.totp_secret)
        self.assertEqual(self.user.mfa_settings["totp"]["backup_codes"], [])
        self.assertTrue(self.user.is_passkey_enabled())
        self.assertFalse(self.user.allows_passwordless_login())
        self.client.force_authenticate(user=None)
        token = self._password_token()
        proof = self._login_request(temp_token=token, counter=2)
        self.assertEqual(self._mfa_login(token, proof).status_code, 200)

    def test_disabling_webauthn_does_not_downgrade_mfa(self):
        self._register()
        with self.settings(WEBAUTHN_ENABLED=False):
            self.assertEqual(self._post("login/options", {}).status_code, 404)
            response = self._post(
                "login",
                {"username": self.user.username, "password": self.password},
                base="auth",
            )
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("access", response.data)

    def test_expired_challenge(self):
        key = self._register()
        data = self._login_request()
        challenge_key = cache.make_key(f"passkey:login:{data['challenge_id']}")
        redis = get_redis_connection()
        self.assertGreater(redis.ttl(challenge_key), 0)
        redis.expire(challenge_key, 0)
        self.assertEqual(self._post("login/verify", data).status_code, 400)
        key.refresh_from_db()
        self.assertIsNone(key.last_used)

    def test_challenge_store_unavailable(self):
        with patch(
            "care.emr.utils.passkey.get_redis_connection", side_effect=RedisError
        ):
            self.assertEqual(self._post("login/options", {}).status_code, 503)

    def test_login_rate_limited(self):
        with patch("care.emr.api.viewsets.passkey.ratelimit", return_value=True):
            for action in ("login/options", "login/verify"):
                self.assertEqual(self._post(action, {}).status_code, 429)

    def test_invalid_settings_request_does_not_echo_password(self):
        response = self._post("settings", {"reauth": {"password": self.password}})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(self.password, response.content.decode())

    def test_revoke_passkey_invalidates_its_sessions_and_preserves_totp(self):
        self.user.totp_secret = random_base32()
        self.user.mfa_settings = {"totp": {"enabled": True}}
        self.user.save(update_fields=["totp_secret", "mfa_settings"])
        key = self._register()
        tokens = self._post("login/verify", self._login_request()).data
        token = self._password_token()
        mfa_tokens = self._mfa_login(
            token, self._login_request(temp_token=token, counter=2)
        ).data
        totp = TOTP(self.user.totp_secret)
        totp_tokens = self._post(
            "login",
            {
                "temp_token": self._password_token(),
                "method": "totp",
                "code": totp.now(),
            },
            base="mfa",
        ).data

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self._post(
            f"{key.external_id}/revoke", {"password": self.password, "code": totp.now()}
        )
        self.assertEqual(response.status_code, 200)
        self.client.credentials()
        for session in (tokens, mfa_tokens):
            current = self.client.get(
                reverse("users-getcurrentuser"),
                HTTP_AUTHORIZATION=f"Bearer {session['access']}",
            )
            self.assertEqual(current.status_code, 403)
            refreshed = self.client.post(
                reverse("token_refresh"), {"refresh": session["refresh"]}, format="json"
            )
            self.assertEqual(refreshed.status_code, 401)
        current = self.client.get(
            reverse("users-getcurrentuser"),
            HTTP_AUTHORIZATION=f"Bearer {totp_tokens['access']}",
        )
        self.assertEqual(current.status_code, 200)
        self.assertTrue(current.data["totp_enabled"])
        self.assertFalse(current.data["passkey_enabled"])

    def test_mfa_rejects_passkey_after_password_reset(self):
        key = self._register()
        token = self._password_token()
        data = self._login_request(temp_token=token)
        self.user.set_password("another password")
        self.user.save(update_fields=["password"])
        response = self._mfa_login(token, data)
        self.assertEqual(response.status_code, 403)
        key.refresh_from_db()
        self.assertIsNone(key.last_used)

    def test_temporary_token_required_for_mfa_options(self):
        self._register()
        tokens = self._post("login/verify", self._login_request()).data
        response = self._post(
            "passkey/options", {"temp_token": tokens["refresh"]}, base="mfa"
        )
        self.assertEqual(response.status_code, 403)

    def test_passwordless_login_denied_if_disabled_during_challenge(self):
        self._register()
        pending = self._login_request(counter=2)
        self.client.force_authenticate(user=self.user)
        response = self._post(
            "settings",
            {
                "allow_passwordless": False,
                "reauth": self._login_request(reauthenticate=True),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertEqual(self._post("login/verify", pending).status_code, 400)
        self._password_token()

    def test_register_rejects_mismatched_credential_id(self):
        data = self._registration_request()
        other = bytes_to_base64url(secrets.token_bytes(32))
        data["credential"].update({"id": other, "rawId": other})
        self.assertEqual(self._post("register/verify", data).status_code, 400)
        self.assertFalse(self.user.passkeys.exists())

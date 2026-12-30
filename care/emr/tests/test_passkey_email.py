from django.core import mail
from django.test import SimpleTestCase

from care.emr.tasks.passkey import send_passkey_changed_email


class PasskeyEmailTests(SimpleTestCase):
    def test_passkey_added(self):
        send_passkey_changed_email("user@example.com", "user", "<Laptop>", added=True)

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["user@example.com"])
        self.assertIn("Passkey added", message.subject)
        self.assertIn("&lt;Laptop&gt;", message.body)

    def test_passkey_revoked(self):
        send_passkey_changed_email("user@example.com", "user", "Phone", added=False)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Passkey revoked", mail.outbox[0].subject)
        self.assertIn("can no longer be used", mail.outbox[0].body)

    def test_no_email_address(self):
        send_passkey_changed_email("", "user", "Phone", added=True)

        self.assertEqual(len(mail.outbox), 0)

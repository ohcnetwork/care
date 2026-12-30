from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string


@shared_task(
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3},
    expires=10 * 60,
)
def send_passkey_changed_email(email: str, username: str, name: str, added: bool):
    if not email:
        return

    subject = (
        "Passkey added to your CARE account"
        if added
        else "Passkey revoked from your CARE account"
    )
    body = render_to_string(
        "email/passkey_changed.html",
        {"username": username, "name": name, "added": added, "subject": subject},
    )
    message = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, (email,))
    message.content_subtype = "html"
    message.send()

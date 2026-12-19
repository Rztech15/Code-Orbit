import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger("codeorbit.email")


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email. The console backend only logs and is blocked outside development."""
    if settings.email_backend == "console":
        log.info("EMAIL (console backend) to=%s subject=%s\n%s", to, subject, body)
        return

    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)

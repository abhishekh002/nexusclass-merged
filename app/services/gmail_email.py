"""Send teacher password reset codes through an authenticated Gmail mailbox."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr


def send_gmail_otp_email(
    gmail_address: str,
    app_password: str,
    to_email: str,
    code: str,
    *,
    subject: str = "Your Nexusclass AI password reset code",
    purpose_line: str = "Your Nexusclass AI password reset code is",
    expiry_note: str = "It expires in 10 minutes. If you did not request it, you can ignore this email.",
) -> None:
    message = EmailMessage()
    message["From"] = formataddr(("Nexusclass AI", gmail_address))
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(f"{purpose_line} {code}.\n\n{expiry_note}")
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as client:
            client.starttls(context=ssl.create_default_context())
            client.login(gmail_address, "".join(app_password.split()))
            client.send_message(message, from_addr=gmail_address, to_addrs=[to_email])
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError(
            "Gmail rejected the sender credentials. The administrator should check the Gmail app password."
        ) from None
    except OSError:
        raise RuntimeError("Could not send the email through Gmail. Try again shortly.") from None


def send_gmail_password_reset_email(
    gmail_address: str, app_password: str, to_email: str, code: str
) -> None:
    send_gmail_otp_email(gmail_address, app_password, to_email, code)


def send_gmail_verification_otp(
    gmail_address: str, app_password: str, to_email: str, code: str
) -> None:
    send_gmail_otp_email(
        gmail_address,
        app_password,
        to_email,
        code,
        subject="Verify your Nexusclass AI teacher email",
        purpose_line="Your Nexusclass AI teacher email verification code is",
        expiry_note="It expires in 10 minutes. Enter it in the registration form to verify your email.",
    )

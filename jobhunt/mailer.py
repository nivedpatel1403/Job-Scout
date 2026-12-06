"""Send the digest over SMTP. Gmail: use an App Password, not your login."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


def send(subject: str, html_body: str) -> None:
    host = (os.getenv("SMTP_HOST") or "").strip() or "smtp.gmail.com"
    port_str = (os.getenv("SMTP_PORT") or "").strip() or "587"
    try:
        port = int(port_str)
    except ValueError:
        raise ValueError(f"invalid SMTP_PORT: {port_str!r}") from None
    user = (os.getenv("SMTP_USER") or "").strip()
    if not user:
        raise RuntimeError("SMTP_USER is not set (see .env.example)")
    password = (os.getenv("SMTP_PASS") or "").strip()
    if not password:
        raise RuntimeError("SMTP_PASS is not set (see .env.example)")
    to_addr = (os.getenv("MAIL_TO") or "").strip() or user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    msg.set_content("This digest is HTML. Open it in an HTML-capable client.")
    msg.add_alternative(html_body, subtype="html")

    attempts = 2
    for attempt in range(attempts):
        connection = None
        try:
            connection = smtplib.SMTP(host, port, timeout=30)
            connection.starttls()
            connection.login(user, password)
        except smtplib.SMTPServerDisconnected:
            if connection is not None:
                connection.close()
            if attempt == attempts - 1:
                raise
            import time
            time.sleep(2)
        except Exception:
            if connection is not None:
                connection.close()
            raise
        else:
            break

    try:
        refused = connection.send_message(msg)
        # smtplib returns a non-empty dict for recipients rejected by the
        # server instead of raising. Treat that as a failed delivery so the
        # caller leaves the digest eligible for retry.
        if isinstance(refused, dict) and refused:
            raise RuntimeError(
                f"SMTP server refused {len(refused)} recipient(s)"
            )
    finally:
        connection.close()
    print("  SMTP server accepted the digest for delivery")

"""SMTP configuration checks with every connection replaced by a mock."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import mailer


@pytest.mark.parametrize("optional_value", [None, "", "   "])
def test_missing_or_blank_optional_settings_use_defaults(monkeypatch, optional_value):
    for key in ("SMTP_HOST", "SMTP_PORT", "MAIL_TO"):
        if optional_value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, optional_value)
    monkeypatch.setenv("SMTP_USER", "sender@example.invalid")
    monkeypatch.setenv("SMTP_PASS", "test-password")
    smtp = MagicMock()
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)

    mailer.send("Test digest", "<p>A match</p>")

    smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=30)
    connection = smtp.return_value
    connection.starttls.assert_called_once_with()
    connection.login.assert_called_once_with("sender@example.invalid", "test-password")
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "sender@example.invalid"
    assert message["Subject"] == "Test digest"


def test_explicit_optional_settings_are_preserved(monkeypatch):
    for key, value in {"SMTP_HOST": " smtp.example.invalid ", "SMTP_PORT": " 2525 ",
                       "SMTP_USER": "sender@example.invalid", "SMTP_PASS": "test-password",
                       "MAIL_TO": " reader@example.invalid "}.items():
        monkeypatch.setenv(key, value)
    smtp = MagicMock()
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)

    mailer.send("Digest", "<p>Test</p>")

    smtp.assert_called_once_with("smtp.example.invalid", 2525, timeout=30)
    message = smtp.return_value.send_message.call_args.args[0]
    assert message["To"] == "reader@example.invalid"


def test_disconnect_while_submitting_is_not_retried(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "sender@example.invalid")
    monkeypatch.setenv("SMTP_PASS", "test-password")
    smtp = MagicMock()
    smtp.return_value.send_message.side_effect = mailer.smtplib.SMTPServerDisconnected(
        "connection lost during submission"
    )
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)

    with pytest.raises(mailer.smtplib.SMTPServerDisconnected):
        mailer.send("Test digest", "<p>A match</p>")

    smtp.assert_called_once()
    smtp.return_value.starttls.assert_called_once()
    smtp.return_value.login.assert_called_once()
    smtp.return_value.send_message.assert_called_once()


def test_setup_login_failure_closes_established_connection(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "sender@example.invalid")
    monkeypatch.setenv("SMTP_PASS", "test-password")
    smtp = MagicMock()
    smtp.return_value.login.side_effect = mailer.smtplib.SMTPAuthenticationError(
        535, "authentication failed",
    )
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)

    with pytest.raises(mailer.smtplib.SMTPAuthenticationError):
        mailer.send("Test digest", "<p>A match</p>")

    smtp.assert_called_once()
    smtp.return_value.starttls.assert_called_once()
    smtp.return_value.login.assert_called_once()
    smtp.return_value.close.assert_called_once()

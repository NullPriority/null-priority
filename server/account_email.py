"""Explicit, TLS-only delivery for one-time sign-in and linking codes."""
from __future__ import annotations

from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate
import re
import smtplib
import ssl
from typing import Mapping
from urllib.parse import urlsplit


class EmailDeliveryError(RuntimeError):
    """A safe boundary for SMTP failures."""


def _domain(name: str) -> bool:
    return (isinstance(name, str) and 0 < len(name) <= 253 and "." in name
            and all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                    for label in name.split(".")))


def normalize_address(address: str) -> str:
    """Support ASCII dot-atom mailboxes only. Do not fold local names or remove aliases."""
    if not isinstance(address, str) or not address.isascii() or len(address) > 254:
        raise ValueError("Enter a valid email address.")
    local, _, domain = address.partition("@")
    if (not _domain(domain) or not 0 < len(local) <= 64
            or any(not re.fullmatch(r"[a-zA-Z0-9!#$%&'*+/=?^_{}|~\x60-]+", part)
                   for part in local.split("."))):
        raise ValueError("Enter a valid email address.")
    return local + "@" + domain.lower()


@dataclass(frozen=True, slots=True)
class EmailSettings:
    origin: str
    sender: str = field(repr=False)
    host: str = field(repr=False)
    port: int
    username: str = field(repr=False)
    password: str = field(repr=False)

    normalize_address = staticmethod(normalize_address)

    def __post_init__(self):
        url = urlsplit(self.origin)
        if (not self.origin.isascii() or url.scheme != "https" or not url.hostname
                or self.origin != "https://" + url.netloc or url.username is not None
                or any(ch.isspace() or not ch.isprintable() for ch in self.origin)
                or "\\" in self.origin or url.port == 0 or not _domain(self.host)
                or self.port not in (465, 587)
                or not self.username or not self.password):
            raise ValueError("Invalid email delivery configuration.")
        normalize_address(self.sender)

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> EmailSettings | None:
        prefix = "NULLPRIORITY_EMAIL_"
        try:
            return cls(
                environment[prefix + "ORIGIN"], environment[prefix + "SENDER"],
                environment[prefix + "HOST"], int(environment.get(prefix + "PORT", "465")),
                environment[prefix + "USERNAME"], environment[prefix + "PASSWORD"],
            )
        except (KeyError, TypeError, ValueError):
            # A partially provisioned mail service cannot disable the other sign-in methods.
            return None


def send_verification_code(settings: EmailSettings, *, address: str, code: str) -> None:
    """The code is never put in a URL, subject, message ID, log, or diagnostic."""
    address = normalize_address(address)
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise ValueError("Invalid verification code.")
    message = EmailMessage()
    message["From"] = settings.sender
    message["To"] = address
    message["Date"] = formatdate(usegmt=True)
    message["Subject"] = "Your Null Priority verification code"
    message.set_content(
        f"Use this one-time code only on the Null Priority screen where you requested it.\n\n{code}\n\n"
        "Never share this code. If you did not request it, you can ignore this message."
    )
    try:
        context = ssl.create_default_context()
        if settings.port == 465:
            client = smtplib.SMTP_SSL(settings.host, settings.port, timeout=10, context=context)
        else:
            client = smtplib.SMTP(settings.host, settings.port, timeout=10)
        with client:
            if settings.port == 587:
                client.starttls(context=context)
            client.login(settings.username, settings.password)
            client.send_message(message)
    except (OSError, ValueError, smtplib.SMTPException):
        raise EmailDeliveryError("Email delivery is unavailable.") from None

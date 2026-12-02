"""Outgoing e-mail behind an adapter.

No real provider exists yet. ``ConsoleEmailSender`` is the **development**
implementation: it writes the message to stdout (not to the structured log)
with a banner saying it was not delivered. It is refused when hosted
(``Settings.email_delivery``). Tests use an in-memory sender.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Protocol, TextIO

from app.core.config import Settings


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


class EmailDeliveryUnavailable(RuntimeError):
    """No e-mail backend is configured for this environment."""


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class ConsoleEmailSender:
    """DEVELOPMENT ONLY: prints e-mails instead of sending them."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream

    async def send(self, message: EmailMessage) -> None:
        stream = self._stream or sys.stdout
        stream.write(
            "\n===== DEVELOPMENT E-MAIL (not delivered) =====\n"
            f"To: {message.to}\nSubject: {message.subject}\n\n{message.body}\n"
            "===== END DEVELOPMENT E-MAIL =====\n"
        )
        stream.flush()


class DisabledEmailSender:
    async def send(self, message: EmailMessage) -> None:
        raise EmailDeliveryUnavailable("e-mail delivery is not configured")


def email_sender_from_settings(settings: Settings) -> EmailSender:
    if settings.email_delivery == "console":
        return ConsoleEmailSender()
    return DisabledEmailSender()

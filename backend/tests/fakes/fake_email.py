"""Fake email sender for tests: records messages and raises for chosen addresses."""

from __future__ import annotations

from app.email.sender import EmailMessage


class FakeEmailSender:
    def __init__(self, fail_for: set[str] | None = None, error_text: str = "send failed") -> None:
        self.fail_for = {a.casefold() for a in (fail_for or set())}
        self.error_text = error_text
        self.attempts: list[EmailMessage] = []  # every send call
        self.sent: list[EmailMessage] = []  # successful sends

    async def send(self, message: EmailMessage) -> None:
        self.attempts.append(message)
        if message.to.casefold() in self.fail_for:
            raise RuntimeError(self.error_text)
        self.sent.append(message)

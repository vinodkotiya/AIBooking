"""Email delivery: message type, sender implementations and the sender factory."""

from __future__ import annotations

import asyncio
import base64
import logging
from dataclasses import dataclass
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailAttachment:
    name: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str
    reply_to: str | None = None
    attachments: tuple[EmailAttachment, ...] = ()


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class NullEmailSender:
    """Used when email is not configured. Logs once per process and sends nothing."""

    _logged = False

    async def send(self, message: EmailMessage) -> None:
        if not NullEmailSender._logged:
            NullEmailSender._logged = True
            logger.info("Email not configured; skipping email sending")


class AcsEmailSender:
    """Sends through ACS Email. Only accepts the message (begin_send), no polling."""

    def __init__(self, sender_address: str, connection_string: str = "", endpoint: str = "") -> None:
        self._sender_address = sender_address
        self._connection_string = connection_string
        self._endpoint = endpoint
        self._client = None

    def _get_client(self):
        if self._client is None:
            from azure.communication.email import EmailClient

            if self._connection_string:
                self._client = EmailClient.from_connection_string(self._connection_string)
            else:
                from azure.identity import DefaultAzureCredential

                self._client = EmailClient(self._endpoint, DefaultAzureCredential())
        return self._client

    def _send_sync(self, message: EmailMessage) -> None:
        payload = {
            "senderAddress": self._sender_address,
            "recipients": {"to": [{"address": message.to}]},
            "content": {
                "subject": message.subject,
                "plainText": message.text,
                "html": message.html,
            },
        }
        if message.reply_to:
            payload["replyTo"] = [{"address": message.reply_to}]
        if message.attachments:
            payload["attachments"] = [
                {
                    "name": a.name,
                    "contentType": a.content_type,
                    "contentInBase64": base64.b64encode(a.content).decode("ascii"),
                }
                for a in message.attachments
            ]
        self._get_client().begin_send(payload)

    async def send(self, message: EmailMessage) -> None:
        await asyncio.to_thread(self._send_sync, message)


_override: EmailSender | None = None


def get_email_sender() -> EmailSender:
    if _override is not None:
        return _override
    s = get_settings()
    sender = (s.email_sender or "").strip()
    conn = (s.acs_email_connection_string or "").strip()
    endpoint = (s.acs_email_endpoint or "").strip()
    if not sender or not (conn or endpoint):
        return NullEmailSender()
    if conn:
        return AcsEmailSender(sender, connection_string=conn)
    return AcsEmailSender(sender, endpoint=endpoint)


def set_email_sender(sender: EmailSender | None) -> None:
    """Test override. Pass None to restore settings-based selection."""
    global _override
    _override = sender

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SendResult:
    provider_message_id: str


class TransientProviderError(Exception):
    """Timeout, 429, or 5xx. The same outbound row is retried."""


class PermanentProviderError(Exception):
    """Rejected template, invalid number, or other non-retryable provider error."""


class WhatsAppProvider(Protocol):
    def send_session(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        to_wa_id: str,
        body: str,
        callback_data: str,
    ) -> SendResult: ...

    def send_template(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        to_wa_id: str,
        template_name: str,
        language: str,
        body: str | None,
        callback_data: str,
    ) -> SendResult: ...

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from app.modules.messaging.providers.base import (
    PermanentProviderError,
    SendResult,
    TransientProviderError,
)


@dataclass
class RecordedCall:
    kind: str
    phone_number_id: str
    to_wa_id: str
    callback_data: str
    template_name: str | None = None
    language: str | None = None
    body: str | None = None


@dataclass
class FakeWhatsAppProvider:
    """Local and CI provider. Records calls and never contacts Meta."""

    calls: list[RecordedCall] = field(default_factory=list)
    next_error: Exception | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def send_session(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        to_wa_id: str,
        body: str,
        callback_data: str,
    ) -> SendResult:
        del access_token
        return self._record(
            RecordedCall(
                kind="session",
                phone_number_id=phone_number_id,
                to_wa_id=to_wa_id,
                callback_data=callback_data,
                body=body,
            )
        )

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
    ) -> SendResult:
        del access_token
        return self._record(
            RecordedCall(
                kind="template",
                phone_number_id=phone_number_id,
                to_wa_id=to_wa_id,
                callback_data=callback_data,
                template_name=template_name,
                language=language,
                body=body,
            )
        )

    def fail_next_transient(self, message: str = "timeout") -> None:
        self.next_error = TransientProviderError(message)

    def fail_next_permanent(self, message: str = "rejected") -> None:
        self.next_error = PermanentProviderError(message)

    def reset(self) -> None:
        with self._lock:
            self.calls.clear()
            self.next_error = None

    def _record(self, call: RecordedCall) -> SendResult:
        with self._lock:
            error = self.next_error
            self.next_error = None
            self.calls.append(call)
            if error is not None:
                raise error
            return SendResult(provider_message_id=f"wamid.fake.{uuid.uuid4()}")


_FAKE_PROVIDER = FakeWhatsAppProvider()


def get_fake_provider() -> FakeWhatsAppProvider:
    return _FAKE_PROVIDER

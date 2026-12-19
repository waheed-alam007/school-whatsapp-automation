from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class InboundMessageReceived:
    school_id: uuid.UUID
    inbound_message_id: uuid.UUID
    wa_id: str
    text: str | None
    received_at: datetime

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EnqueueCommand:
    school_id: uuid.UUID
    idempotency_key: str
    source_module: str
    source_id: uuid.UUID
    to_e164: str
    intent: str
    body: str | None = None
    language: str = "en"
    template_variables: dict[str, str] = field(default_factory=dict)
    request_id: str | None = None


@dataclass(frozen=True)
class OutboundRef:
    id: uuid.UUID
    school_id: uuid.UUID
    status: str
    idempotency_key: str
    mode: str

from __future__ import annotations

STATUS_RANK = {
    "queued": 0,
    "sending": 0,
    "retry_wait": 0,
    "failed": 1,
    "sent": 2,
    "delivered": 3,
    "read": 4,
    "cancelled": 5,
}

TERMINAL_SEND_STATUSES = frozenset({"sent", "delivered", "read", "failed", "cancelled"})
PROVIDER_STATUSES = frozenset({"sent", "delivered", "read", "failed"})


def can_advance_status(current: str, incoming: str) -> bool:
    if incoming not in PROVIDER_STATUSES:
        return False
    if current in {"cancelled", "read"}:
        return False
    if incoming == "failed":
        return current in {"queued", "sending", "retry_wait", "sent"}
    if current == "failed":
        return incoming in {"delivered", "read"}
    return STATUS_RANK.get(incoming, -1) > STATUS_RANK.get(current, -1)

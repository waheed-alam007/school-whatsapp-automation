from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

SESSION_WINDOW = timedelta(hours=24)

TEMPLATE_INTENTS = frozenset(
    {
        "notice",
        "homework",
        "attendance_absent",
        "fee_due",
        "exam_reminder",
        "result_published",
        "admission_followup",
        "admission_form",
        "staff_alert",
    }
)


@dataclass(frozen=True)
class PolicyDecision:
    mode: str
    status: str
    last_error: str | None = None


def window_is_open(now: datetime, last_inbound_at: datetime | None) -> bool:
    if last_inbound_at is None:
        return False
    return now - last_inbound_at <= SESSION_WINDOW


def decide_send_mode(
    *,
    now: datetime,
    last_inbound_at: datetime | None,
    has_approved_template: bool,
    opted_in: bool,
) -> PolicyDecision:
    """Choose session text or an approved template. Callers cannot override this."""
    if window_is_open(now, last_inbound_at):
        return PolicyDecision(mode="session", status="queued")
    if not has_approved_template:
        return PolicyDecision(mode="template", status="failed", last_error="template_missing")
    if not opted_in:
        return PolicyDecision(mode="template", status="failed", last_error="opt_in_missing")
    return PolicyDecision(mode="template", status="queued")

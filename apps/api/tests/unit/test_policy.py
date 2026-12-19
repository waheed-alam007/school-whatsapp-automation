from datetime import UTC, datetime, timedelta

from app.modules.messaging.policy import decide_send_mode, window_is_open

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


def test_session_allowed_inside_24_hour_window() -> None:
    decision = decide_send_mode(
        now=NOW,
        last_inbound_at=NOW - timedelta(hours=2),
        has_approved_template=False,
        opted_in=False,
    )
    assert decision.mode == "session"
    assert decision.status == "queued"
    assert window_is_open(NOW, NOW - timedelta(hours=23, minutes=59))


def test_template_used_outside_window_when_opted_in_and_approved() -> None:
    decision = decide_send_mode(
        now=NOW,
        last_inbound_at=NOW - timedelta(hours=25),
        has_approved_template=True,
        opted_in=True,
    )
    assert decision.mode == "template"
    assert decision.status == "queued"


def test_missing_template_outside_window_fails_terminally() -> None:
    decision = decide_send_mode(
        now=NOW,
        last_inbound_at=None,
        has_approved_template=False,
        opted_in=True,
    )
    assert decision.mode == "template"
    assert decision.status == "failed"
    assert decision.last_error == "template_missing"


def test_missing_opt_in_outside_window_fails_terminally() -> None:
    decision = decide_send_mode(
        now=NOW,
        last_inbound_at=NOW - timedelta(days=2),
        has_approved_template=True,
        opted_in=False,
    )
    assert decision.status == "failed"
    assert decision.last_error == "opt_in_missing"


def test_window_closed_at_exactly_over_24_hours() -> None:
    assert not window_is_open(NOW, NOW - timedelta(hours=24, seconds=1))

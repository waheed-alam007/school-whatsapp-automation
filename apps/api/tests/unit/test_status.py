from app.modules.messaging.status import can_advance_status


def test_status_moves_forward_only() -> None:
    assert can_advance_status("sent", "delivered")
    assert can_advance_status("delivered", "read")
    assert not can_advance_status("read", "sent")
    assert not can_advance_status("read", "delivered")
    assert not can_advance_status("delivered", "sent")

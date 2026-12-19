from __future__ import annotations

import hashlib
import hmac


def verify_signature(raw_body: bytes, header_value: str | None, app_secret: str) -> bool:
    if not header_value or not header_value.startswith("sha256="):
        return False
    received = header_value.removeprefix("sha256=")
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if len(received) != len(expected):
        return False
    return hmac.compare_digest(received, expected)


def event_key_for_body(raw_body: bytes) -> str:
    return hashlib.sha256(raw_body).hexdigest()


def verify_token_matches(received: str | None, expected: str) -> bool:
    if received is None:
        return False
    if len(received) != len(expected):
        return False
    return hmac.compare_digest(received, expected)

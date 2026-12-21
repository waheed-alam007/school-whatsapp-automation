from __future__ import annotations

import re

from app.core.errors import AppError

E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def require_e164(phone: str, *, field: str = "phone_e164") -> str:
    value = phone.strip()
    if not E164.match(value):
        raise AppError("validation_error", f"{field} must be E.164")
    return value

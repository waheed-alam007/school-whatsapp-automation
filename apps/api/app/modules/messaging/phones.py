from __future__ import annotations


def wa_id_from_e164(phone_e164: str) -> str:
    return "".join(character for character in phone_e164 if character.isdigit())


def e164_from_wa_id(wa_id: str) -> str:
    digits = wa_id_from_e164(wa_id)
    return f"+{digits}" if digits else wa_id

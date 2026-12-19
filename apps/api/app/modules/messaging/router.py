from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.modules.messaging.service import accept_webhook
from app.modules.messaging.signatures import verify_token_matches

router = APIRouter()


@router.get("/webhooks/whatsapp")
def whatsapp_challenge(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> Response:
    settings = get_settings()
    if hub_mode == "subscribe" and verify_token_matches(
        hub_verify_token, settings.whatsapp_verify_token
    ):
        return PlainTextResponse(hub_challenge or "")
    return Response(status_code=403)


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook(
    request: Request, session: Annotated[Session, Depends(get_session)]
) -> Response:
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    result = accept_webhook(session, raw_body, signature)
    if result == "unauthorized":
        return Response(status_code=401)
    return Response(status_code=200)

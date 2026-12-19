from __future__ import annotations

import logging

import httpx

from app.modules.messaging.providers.base import (
    PermanentProviderError,
    SendResult,
    TransientProviderError,
)

logger = logging.getLogger("app.messaging.whatsapp")

GRAPH_HOST = "https://graph.facebook.com"
DEFAULT_TIMEOUT_SECONDS = 15.0


class WhatsAppCloudClient:
    """The only Cloud API client. Callers outside providers must not import this module."""

    def __init__(
        self, api_version: str = "v21.0", timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ):
        self.api_version = api_version
        self.timeout_seconds = timeout_seconds

    def send_session(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        to_wa_id: str,
        body: str,
        callback_data: str,
    ) -> SendResult:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "text",
            "text": {"preview_url": False, "body": body},
            "biz_opaque_callback_data": callback_data,
        }
        return self._post(phone_number_id, access_token, payload)

    def send_template(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        to_wa_id: str,
        template_name: str,
        language: str,
        body: str | None,
        callback_data: str,
    ) -> SendResult:
        template: dict[str, object] = {
            "name": template_name,
            "language": {"code": language},
        }
        if body:
            template["components"] = [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": body}],
                }
            ]
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "template",
            "template": template,
            "biz_opaque_callback_data": callback_data,
        }
        return self._post(phone_number_id, access_token, payload)

    def _post(
        self, phone_number_id: str, access_token: str, payload: dict[str, object]
    ) -> SendResult:
        url = f"{GRAPH_HOST}/{self.api_version}/{phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        try:
            response = httpx.post(
                url, json=payload, headers=headers, timeout=self.timeout_seconds
            )
        except httpx.TimeoutException as exc:
            logger.warning("whatsapp provider timeout", extra={"module_name": "messaging"})
            raise TransientProviderError("timeout") from exc
        except httpx.HTTPError as exc:
            logger.warning("whatsapp provider transport error", extra={"module_name": "messaging"})
            raise TransientProviderError("transport_error") from exc

        if response.status_code == 429 or response.status_code >= 500:
            logger.warning(
                "whatsapp provider transient status",
                extra={"module_name": "messaging", "status_code": response.status_code},
            )
            raise TransientProviderError(f"http_{response.status_code}")
        if response.status_code >= 400:
            logger.warning(
                "whatsapp provider permanent status",
                extra={"module_name": "messaging", "status_code": response.status_code},
            )
            raise PermanentProviderError(f"http_{response.status_code}")

        data = response.json()
        messages = data.get("messages") or []
        if not messages or not messages[0].get("id"):
            raise TransientProviderError("missing_provider_message_id")
        return SendResult(provider_message_id=str(messages[0]["id"]))

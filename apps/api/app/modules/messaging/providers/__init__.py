from __future__ import annotations

from app.core.config import get_settings
from app.modules.messaging.providers.base import (
    PermanentProviderError,
    SendResult,
    TransientProviderError,
    WhatsAppProvider,
)
from app.modules.messaging.providers.fake import FakeWhatsAppProvider, get_fake_provider

__all__ = [
    "FakeWhatsAppProvider",
    "PermanentProviderError",
    "SendResult",
    "TransientProviderError",
    "WhatsAppProvider",
    "get_fake_provider",
    "get_provider",
]


def get_provider() -> WhatsAppProvider:
    settings = get_settings()
    if settings.whatsapp_provider == "whatsapp":
        from app.modules.messaging.providers.whatsapp import WhatsAppCloudClient

        return WhatsAppCloudClient(api_version=settings.whatsapp_graph_api_version)
    return get_fake_provider()

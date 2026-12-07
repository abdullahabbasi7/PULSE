"""WhatsApp Business Platform (Cloud API) helpers for M4: signature check, reading webhook
payloads and sending text replies.

Meta's documentation: https://developers.facebook.com/docs/whatsapp/cloud-api
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

import httpx

from app.modules.concierge.config import concierge_settings


@dataclass
class Incoming:
    wa_message_id: str
    from_number: str  # international digits without '+', as WhatsApp sends them
    name: str | None
    kind: str  # text, image, audio, location, ...
    text: str


def valid_signature(app_secret: str | None, body: bytes, header: str | None) -> bool:
    """X-Hub-Signature-256 is 'sha256=' + HMAC-SHA256 of the raw body with the app secret."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def sign(app_secret: str, body: bytes) -> str:
    """The header value WhatsApp would send (used by tests and the local webhook demo)."""
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


def read_messages(payload: dict, phone_number_id: str | None = None) -> list[Incoming]:
    """Client messages in a webhook payload. Delivery and read receipts ('statuses') are ignored."""
    found: list[Incoming] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            metadata = value.get("metadata") or {}
            if phone_number_id and metadata.get("phone_number_id") not in (None, phone_number_id):
                continue
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts") or []}
            for message in value.get("messages") or []:
                kind = message.get("type", "unknown")
                if kind == "text":
                    text = (message.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (message.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    reply = (message.get("interactive") or {})
                    text = ((reply.get("button_reply") or reply.get("list_reply") or {}).get("title")) or ""
                else:
                    caption = (message.get(kind) or {}).get("caption") if isinstance(message.get(kind), dict) else None
                    text = caption or f"[{kind}]"
                found.append(
                    Incoming(
                        wa_message_id=message.get("id", ""),
                        from_number=message.get("from", ""),
                        name=names.get(message.get("from")),
                        kind="text" if kind in ("text", "button", "interactive") else kind,
                        text=text[:4000],
                    )
                )
    return found


def send_text(phone_number_id: str, access_token: str, to_number: str, text: str) -> tuple[bool, str | None]:
    """Send a text message. Returns (sent, error). WhatsApp only delivers free-form text within
    24 hours of the client's last message; after that it answers with an error that is shown to staff."""
    url = f"{concierge_settings.whatsapp_graph_url}/{phone_number_id}/messages"
    body = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number.lstrip("+"),
        "type": "text",
        "text": {"preview_url": False, "body": text[:4096]},
    }
    try:
        response = httpx.post(url, json=body, headers={"Authorization": f"Bearer {access_token}"}, timeout=10)
    except httpx.HTTPError as error:
        return False, f"Could not reach WhatsApp: {error.__class__.__name__}"
    if response.status_code >= 400:
        try:
            detail = response.json().get("error", {}).get("message", "")
        except ValueError:
            detail = ""
        return False, f"WhatsApp refused the message ({response.status_code}) {detail}".strip()
    return True, None

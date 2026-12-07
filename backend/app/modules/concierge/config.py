"""Settings for the M4 concierge, read from environment variables or backend/.env.

Kept apart from app/core/config.py so that the Phase 2 modules do not edit the same file.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class ConciergeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "off" (default): answers are the retrieved knowledge-base passages themselves.
    # "claude": Claude writes the answer from the retrieved passages, in the client's language.
    concierge_llm: str = "off"
    concierge_llm_model: str = "claude-opus-5-5"
    concierge_llm_timeout: float = 8.0
    # Leave empty to let the Anthropic SDK find credentials itself (ANTHROPIC_API_KEY or `ant auth login`).
    anthropic_api_key: str | None = None

    # A knowledge-base passage must be at least this similar (cosine) to the question to be used.
    concierge_min_similarity: float = 0.30
    # Below this intent confidence the assistant treats the message as unclear.
    concierge_min_intent_confidence: float = 0.40

    # WhatsApp Cloud API (Graph API) version used to send replies.
    whatsapp_graph_url: str = "https://graph.facebook.com/v21.0"
    # When false, replies to WhatsApp conversations are stored but not sent (useful in development).
    whatsapp_send: bool = True


concierge_settings = ConciergeSettings()

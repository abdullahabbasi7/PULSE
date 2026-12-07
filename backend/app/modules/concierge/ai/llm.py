"""Optional language-model writer for knowledge-base answers (M4).

By default the concierge answers with the retrieved passage itself (extractive answering), which
needs no paid service. When CONCIERGE_LLM=claude and an Anthropic credential is available, the
retrieved passages are given to Claude, which writes a short answer in the client's own language.
It is told to use only those passages and to reply HANDOFF when they do not answer the question;
any failure (no key, timeout, refusal, HANDOFF) falls back to the extractive answer or a handoff.
"""

from __future__ import annotations

import logging

from app.modules.concierge.config import concierge_settings

log = logging.getLogger(__name__)

SYSTEM = """You are the WhatsApp assistant of a catering company. You answer client questions using ONLY the
knowledge-base passages provided in the message. Rules:
- Reply in the client's language: {language_name}. For Roman Urdu, write Urdu in Latin letters as Pakistani clients do.
- Keep it short and friendly: at most 4 sentences or a short list, plain text, no markdown headings.
- Use only facts from the passages. If the passages do not answer the question, reply with exactly: HANDOFF
- Never confirm a booking, a date's availability, a discount or a final price. Prices from the passages are list
  prices; say the team confirms the final price in a written quotation.
- Do not mention passages, a knowledge base or that you are an AI model."""

LANGUAGE_NAMES = {"en": "English", "ur": "Urdu (Urdu script)", "roman_ur": "Roman Urdu"}


def llm_enabled() -> bool:
    return concierge_settings.concierge_llm.lower() == "claude"


def write_answer(question: str, passages: list[str], language: str, company: str) -> str | None:
    """Return Claude's grounded answer, or None to fall back."""
    if not llm_enabled() or not passages:
        return None
    try:
        import anthropic
    except ImportError:
        log.warning("CONCIERGE_LLM=claude but the anthropic package is not installed")
        return None
    try:
        kwargs = {"timeout": concierge_settings.concierge_llm_timeout, "max_retries": 0}
        if concierge_settings.anthropic_api_key:
            kwargs["api_key"] = concierge_settings.anthropic_api_key
        client = anthropic.Anthropic(**kwargs)
        context = "\n\n".join(f"[{i + 1}] {p}" for i, p in enumerate(passages))
        response = client.messages.create(
            model=concierge_settings.concierge_llm_model,
            max_tokens=1024,
            output_config={"effort": "low"},
            system=SYSTEM.format(language_name=LANGUAGE_NAMES.get(language, "English")),
            messages=[
                {
                    "role": "user",
                    "content": f"Company: {company}\n\nPassages:\n{context}\n\nClient's message:\n{question}",
                }
            ],
        )
    except Exception as error:  # network, credentials, rate limit: never break the chat
        log.warning("Claude answer failed: %r", error)
        return None
    if response.stop_reason == "refusal":
        return None
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text or text.upper().startswith("HANDOFF"):
        return None
    return text

"""The concierge's decision for one client message (M4).

`respond()` is a pure function: it gets the message, the details collected so far and a search
function, and returns what to reply and whether to pass the chat to staff. It never writes to the
database, so it is easy to test and to show step by step in the simulator.

Order of decisions
1. STOP / "band karo"  -> stop automatic replies (FR44.15).
2. Language detection  (FR44.4) and intent classification (FR44.5).
3. Asks for a person or complains -> hand over to staff (FR44.10).
4. Event details are extracted with the M1 inquiry reader and merged into the conversation (FR44.8).
5. Questions are answered only from retrieved knowledge-base passages (FR44.7); nothing similar
   enough -> hand over instead of guessing.
6. Once event type, date and guest count are known, summarise and hand over for a quotation;
   the assistant never confirms a booking, date or price itself (FR44.9).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from app.modules.concierge.ai import llm, replies
from app.modules.concierge.ai.language import concepts, detect_language
from app.modules.concierge.ai.retrieval import embed, rerank

REQUIRED = ("event_type", "event_date", "guest_count")
QUESTION_INTENTS = {"ask_menu", "ask_price", "ask_policy", "ask_info"}
EVENT_INTENTS = {"event_details", "check_availability"}
EVENT_CONCEPTS = {"wedding", "walima", "mehndi", "corporate", "birthday"}
_EVENT_WORDS = re.compile(
    r"\b(shadi|shaadi|wedding|barat|baraat|nikah|walima|valima|mehndi|mehendi|mayun|mangni|engagement|birthday|"
    r"salgirah|corporate|office|conference|seminar|milad|quran khwani|dinner|party|aqeeqa)\b|شادی|ولیمہ|مہندی|بارات|منگنی|نکاح|سالگرہ",
    re.IGNORECASE,
)
_STOP_WORDS = {"stop", "unsubscribe", "band karo", "band kar do", "message band karo", "بند کرو", "بند کریں"}

HANDOFF_REASONS = {
    "person": "Client asked to talk to a person",
    "complaint": "Client has a complaint",
    "unknown": "Question not covered by the knowledge base",
    "unclear": "Message unclear",
    "lead_ready": "Event details complete: ready for availability check and quotation",
    "media": "Client sent a message that is not text",
    "auto_reply_off": "Automatic replies are switched off",
}


@dataclass
class Hit:
    entry_id: str
    title: str
    kind: str
    text: str
    score: float


@dataclass
class Decision:
    language: str
    intent: str | None = None
    confidence: float | None = None
    alternatives: list[dict] = field(default_factory=list)
    reply: str | None = None
    handoff: str | None = None  # key of HANDOFF_REASONS
    details: dict = field(default_factory=dict)
    extracted: dict = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    answered_by: str = "rules"  # rules | retrieval | llm | none
    opt_out: bool = False

    def analysis(self) -> dict:
        return {
            "alternatives": self.alternatives,
            "extracted": self.extracted,
            "sources": self.sources,
            "answered_by": self.answered_by,
            "handoff": self.handoff,
        }


def is_stop(text: str) -> bool:
    return re.sub(r"[^\w\s؀-ۿ]", "", text.lower()).strip() in _STOP_WORDS


def extract_details(text: str, intent: str, reader, today: date) -> dict:
    """Event details found in this message, as the booking form names them."""
    if intent not in EVENT_INTENTS | {"ask_price"}:
        return {}
    parsed = reader.parse(text, today=today)
    found: dict = {}
    mentions_event = bool(_EVENT_WORDS.search(text)) or bool(EVENT_CONCEPTS & set(concepts(text)))
    if mentions_event and parsed.get("event_type_confidence", 0) >= 0.4:
        found["event_type"] = parsed["event_type"]
    if parsed.get("guest_count"):
        found["guest_count"] = parsed["guest_count"]
    if intent in EVENT_INTENTS:
        for key in ("event_date", "start_time", "venue"):
            if parsed.get(key):
                found[key] = parsed[key]
        if parsed.get("menu"):
            found["menu"] = parsed["menu"]
    return found


def merge(details: dict, found: dict) -> dict:
    merged = dict(details)
    for key, value in found.items():
        if key == "menu":
            existing = list(merged.get("menu") or [])
            merged["menu"] = existing + [d for d in value if d.lower() not in {e.lower() for e in existing}]
        else:
            merged[key] = value
    return merged


def _best_lines(question: str, passage: str, limit: int = 3) -> str:
    """The lines of a passage that best match the question, in their original order."""
    body = passage.split(": ", 1)[1] if ": " in passage else passage
    units = [u.strip() for u in re.split(r"\n|(?<=[.!?۔])\s+", body) if u.strip()]
    if len(units) <= limit:
        return "\n".join(units)
    q = embed(question)
    scores = np.array([float(embed(u) @ q) for u in units])
    keep = sorted(np.argsort(-scores)[:limit])
    return "\n".join(units[i] for i in keep)


def answer_question(text: str, intent: str, language: str, search: Callable[[str], list[Hit]], min_similarity: float,
                    company: str) -> tuple[str | None, list[Hit], str]:
    hits = []
    for score, h in rerank(text, search(text)):
        if score >= min_similarity:
            hits.append(Hit(h.entry_id, h.title, h.kind, h.text, score))
    if not hits:
        return None, [], "none"
    used = hits[:3]
    written = llm.write_answer(text, [h.text for h in used], language, company)
    if written:
        return written, used, "llm"
    # The best passage, plus the best passage of a second entry when it scores close to the first:
    # a question such as "advance kitna hai?" touches both the payment and the cancellation terms.
    best = used[0]
    chosen = [best]
    second = next((h for h in used[1:] if h.entry_id != best.entry_id), None)
    if second is not None and second.score >= 0.6 * best.score:
        chosen.append(second)
    limit = 3 if len(chosen) == 1 else 2
    sections = [f"*{h.title}*\n{_best_lines(text, h.text, limit)}" for h in chosen]
    answer = replies.say("answer_intro", language) + "\n" + "\n\n".join(sections)
    if intent == "ask_price":
        answer += "\n" + replies.say("price_note", language)
    return answer, chosen, "retrieval"


def respond(text: str, details: dict, **kwargs) -> Decision:
    """Decide the reply. A salaam is always returned first, even when the message also asks
    something ("salam, gold package ka rate?" -> "Wa alaikum assalam! ...")."""
    d = _respond(text, details, **kwargs)
    if d.reply and not d.opt_out:
        d.reply = replies.with_salaam_back(text, d.language, d.reply)
    return d


def _respond(
    text: str,
    details: dict,
    *,
    intents,
    reader,
    today: date,
    search: Callable[[str], list[Hit]],
    company: str = "our company",
    welcome_note: str | None = None,
    min_similarity: float = 0.30,
    min_confidence: float = 0.40,
) -> Decision:
    language = detect_language(text)
    if is_stop(text):
        return Decision(language=language, reply=replies.say("opted_out", language), opt_out=True, details=details)

    prediction = intents.predict(text)
    if replies.is_greeting(text):
        # Bare greetings are decided by rule, so a retrained model can never send a salaam to staff.
        prediction = {"intent": "greeting", "confidence": 1.0, "alternatives": []}
    elif replies.is_closing(text):
        prediction = {"intent": "thanks_bye", "confidence": 1.0, "alternatives": []}
    intent, confidence = prediction["intent"], prediction["confidence"]
    d = Decision(language=language, intent=intent, confidence=confidence, alternatives=prediction["alternatives"],
                 details=dict(details))

    if intent in ("ask_human", "complaint") and confidence >= min_confidence:
        d.handoff = "person" if intent == "ask_human" else "complaint"
        d.reply = replies.say("handoff_person" if intent == "ask_human" else "handoff_complaint", language)
        return d

    parts: list[str] = []

    if intent == "greeting" and confidence >= min_confidence:
        parts.append(replies.greeting_reply(text, language, company))
        if welcome_note:
            parts.append(welcome_note)
        d.reply = "\n\n".join(parts)
        return d
    if intent == "thanks_bye" and confidence >= min_confidence:
        d.reply = replies.closing_reply(text, language)
        return d

    # Event details (FR44.8).
    d.extracted = extract_details(text, intent, reader, today)
    d.details = merge(details, d.extracted)

    # Questions answered from the knowledge base (FR44.7). Unclear messages, and "event details"
    # in which no detail was found, also try the knowledge base.
    vague_event = intent == "event_details" and not d.extracted
    if intent in QUESTION_INTENTS or confidence < min_confidence or vague_event:
        answer, used, d.answered_by = answer_question(text, intent, language, search, min_similarity, company)
        d.sources = [{"entry_id": h.entry_id, "title": h.title, "kind": h.kind, "score": round(h.score, 3)} for h in used]
        if answer is None:
            d.handoff = "unknown" if intent in QUESTION_INTENTS else "unclear"
            d.reply = replies.say("handoff_unknown", language)
            return d
        parts.append(answer)

    # Collecting event details (FR44.8, FR44.9).
    collecting = intent == "check_availability" or bool(d.extracted)
    if collecting:
        if d.extracted:
            parts.append(replies.say("noted", language, summary=replies.summarise(d.extracted, language)))
        if intent == "check_availability":
            parts.append(replies.say("availability", language))
        missing = [f for f in REQUIRED if not d.details.get(f)]
        if missing:
            parts.append(replies.say("ask_missing", language, fields=replies.missing_fields(missing, language)))
        elif d.extracted or intent == "check_availability":
            parts.append(replies.say("lead_ready", language))
            d.handoff = "lead_ready"

    if not parts:
        d.handoff = "unclear"
        d.reply = replies.say("handoff_unknown", language)
        return d
    d.reply = "\n\n".join(parts)
    return d

"""Database work for the M4 concierge: indexing the knowledge base, searching it, and handling one
incoming or outgoing message. Routes and the webhook call these inside a request transaction whose
company is already set, so row-level security limits every query to that company."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.ai_cache import get_model
from app.core.clock import company_today
from app.core.config import settings
from app.models import Company, User
from app.modules.bookings.models import Booking, BookingHistory, Client
from app.modules.bookings.routes import get_reader
from app.modules.concierge import whatsapp
from app.modules.concierge.ai import replies
from app.modules.concierge.ai.intents import IntentClassifier
from app.modules.concierge.ai.responder import HANDOFF_REASONS, Decision, Hit, respond
from app.modules.concierge.ai.retrieval import embed, has_content, split_passages, to_pgvector
from app.modules.concierge.ai.train import MODEL_FILE, train_and_save
from app.modules.concierge.config import concierge_settings
from app.modules.concierge.models import ConciergeSettings, Conversation, ConversationMessage, KbEntry


def get_intents() -> IntentClassifier:
    path = Path(settings.ai_model_dir) / MODEL_FILE
    return get_model("concierge_intents", lambda: IntentClassifier.load(path), train_and_save)


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- settings

def get_settings(session: Session, company_id: uuid.UUID) -> ConciergeSettings:
    row = session.scalar(select(ConciergeSettings))
    if row is None:
        row = ConciergeSettings(
            id=uuid.uuid4(), company_id=company_id, enabled=True, auto_reply=True,
            webhook_key=secrets.token_urlsafe(24), verify_token=secrets.token_urlsafe(18),
        )
        session.add(row)
        session.flush()
    return row


def find_webhook(session: Session, key: str) -> dict | None:
    row = session.execute(
        text("SELECT * FROM concierge_find_webhook(:key)"), {"key": key}
    ).mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------- knowledge base

def index_entry(session: Session, entry: KbEntry) -> int:
    """(Re)build the passages of one entry. Returns how many passages it has."""
    session.execute(text("DELETE FROM kb_passages WHERE entry_id = :id"), {"id": entry.id})
    if not entry.is_active:
        return 0
    passages = split_passages(entry.title, entry.body)
    for position, passage in enumerate(passages):
        session.execute(
            text(
                "INSERT INTO kb_passages (id, company_id, entry_id, position, text, embedding) "
                "VALUES (:id, :company, :entry, :pos, :text, CAST(:vec AS vector))"
            ),
            {"id": uuid.uuid4(), "company": entry.company_id, "entry": entry.id, "pos": position,
             "text": passage, "vec": to_pgvector(embed(passage))},
        )
    return len(passages)


def search(session: Session, question: str, limit: int = 8) -> list[Hit]:
    """Nearest passages by cosine similarity (pgvector), from this company's active entries only."""
    if not has_content(question):
        return []  # a bare greeting ("hi", "salam") has nothing to look up
    rows = session.execute(
        text(
            "SELECT p.entry_id, e.title, e.kind, p.text, 1 - (p.embedding <=> CAST(:q AS vector)) AS score "
            "FROM kb_passages p JOIN kb_entries e ON e.id = p.entry_id AND e.company_id = p.company_id "
            "WHERE e.is_active ORDER BY p.embedding <=> CAST(:q AS vector) LIMIT :limit"
        ),
        {"q": to_pgvector(embed(question)), "limit": limit},
    ).all()
    return [Hit(str(r.entry_id), r.title, r.kind, r.text, float(r.score)) for r in rows]


# ---------------------------------------------------------------- conversations

def _digits(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


def find_client(session: Session, phone: str) -> Client | None:
    """The client record with the same mobile number (compared on the last 10 digits)."""
    tail = _digits(phone)[-10:]
    if len(tail) < 8:
        return None
    return session.scalar(
        select(Client).where(text("right(regexp_replace(coalesce(clients.phone, ''), '\\D', '', 'g'), 10) = :tail"))
        .params(tail=tail).limit(1)
    )


def get_conversation(session: Session, company_id: uuid.UUID, channel: str, phone: str, name: str | None) -> Conversation:
    phone = "+" + _digits(phone)
    conv = session.scalar(
        select(Conversation).where(Conversation.channel == channel, Conversation.client_phone == phone)
    )
    if conv is None:
        client = find_client(session, phone)
        conv = Conversation(
            id=uuid.uuid4(), company_id=company_id, channel=channel, client_phone=phone,
            client_name=name or (client.name if client else None), client_id=client.id if client else None,
            status="bot", details={}, unread=0,
        )
        session.add(conv)
        session.flush()
    elif name and not conv.client_name:
        conv.client_name = name
    return conv


def _deliver(session: Session, conv: Conversation, message: ConversationMessage, cfg: ConciergeSettings) -> None:
    if conv.channel == "simulator":
        message.delivery = "simulated"
        return
    if not (concierge_settings.whatsapp_send and cfg.phone_number_id and cfg.access_token):
        message.delivery = "not_sent"
        message.delivery_error = "WhatsApp is not connected (Settings tab), so the reply was saved but not sent."
        return
    sent, error = whatsapp.send_text(cfg.phone_number_id, cfg.access_token, conv.client_phone, message.text)
    message.delivery = "sent" if sent else "failed"
    message.delivery_error = error


def _hand_off(conv: Conversation, reason_key: str) -> None:
    conv.status = "waiting"
    conv.handoff_reason = HANDOFF_REASONS[reason_key]


def handle_incoming(
    session: Session,
    company_id: uuid.UUID,
    conv: Conversation,
    body: str,
    *,
    kind: str = "text",
    wa_message_id: str | None = None,
) -> tuple[ConversationMessage | None, ConversationMessage | None, Decision | None]:
    """Store a client message and, when the assistant is in charge, decide and send its reply.
    Returns (client message, assistant reply, decision); (None, None, None) for a duplicate."""
    if wa_message_id and session.scalar(
        select(ConversationMessage.id).where(ConversationMessage.wa_message_id == wa_message_id)
    ):
        return None, None, None  # WhatsApp delivered the same message again
    cfg = get_settings(session, company_id)
    received = now()
    incoming = ConversationMessage(
        id=uuid.uuid4(), company_id=company_id, conversation_id=conv.id, direction="in", sender="client",
        text=body, wa_message_id=wa_message_id, delivery="received", created_at=received,
    )
    session.add(incoming)
    conv.unread += 1
    conv.last_message_at = received
    conv.last_client_message_at = received
    if conv.status == "closed":
        conv.status, conv.handoff_reason = "bot", None

    decision: Decision | None = None
    reply_text: str | None = None
    if conv.status in ("waiting", "staff"):
        pass  # a person is handling this chat: the assistant stays quiet
    elif not (cfg.enabled and cfg.auto_reply):
        _hand_off(conv, "auto_reply_off")
    elif kind != "text":
        decision = Decision(language=conv.language or "en", handoff="media")
        reply_text = replies.say("handoff_media", decision.language)
        _hand_off(conv, "media")
    elif conv.opted_out:
        if body.strip().lower() in ("start", "shuru", "شروع"):
            conv.opted_out = False
    else:
        company = session.get(Company, company_id)
        decision = respond(
            body, conv.details or {},
            intents=get_intents(), reader=get_reader(), today=company_today(session, company_id),
            search=lambda q: search(session, q),
            company=company.name if company else "our company", welcome_note=cfg.welcome_note,
            min_similarity=concierge_settings.concierge_min_similarity,
            min_confidence=concierge_settings.concierge_min_intent_confidence,
        )
        reply_text = decision.reply
        conv.language = decision.language
        conv.details = decision.details
        if decision.opt_out:
            conv.opted_out = True
        if decision.handoff:
            _hand_off(conv, decision.handoff)

    if decision is not None:
        incoming.language = decision.language
        incoming.intent = decision.intent
        incoming.intent_confidence = decision.confidence
        incoming.analysis = decision.analysis()

    reply: ConversationMessage | None = None
    if reply_text:
        reply = ConversationMessage(
            id=uuid.uuid4(), company_id=company_id, conversation_id=conv.id, direction="out",
            sender="assistant", text=reply_text, language=decision.language if decision else None, created_at=now(),
        )
        session.add(reply)
        _deliver(session, conv, reply, cfg)
        conv.last_message_at = now()
    session.flush()
    return incoming, reply, decision


def staff_reply(session: Session, conv: Conversation, user: User, body: str) -> ConversationMessage:
    cfg = get_settings(session, conv.company_id)
    message = ConversationMessage(
        id=uuid.uuid4(), company_id=conv.company_id, conversation_id=conv.id, direction="out",
        sender="staff", staff_id=user.id, text=body, created_at=now(),
    )
    session.add(message)
    _deliver(session, conv, message, cfg)
    conv.status = "staff"
    conv.assigned_to = user.id
    conv.unread = 0
    conv.last_message_at = now()
    session.flush()
    return message


def booking_from_conversation(session: Session, conv: Conversation, user: User, fields: dict) -> Booking:
    """Create an M1 booking in the 'inquiry' state from details a manager has reviewed (FR44.13)."""
    client = session.get(Client, conv.client_id) if conv.client_id else find_client(session, conv.client_phone)
    if client is None:
        client = Client(id=uuid.uuid4(), company_id=conv.company_id, name=fields.pop("client_name", None) or conv.client_name
                        or "WhatsApp client", phone=conv.client_phone)
        session.add(client)
        session.flush()
    fields.pop("client_name", None)
    transcript = session.scalars(
        select(ConversationMessage.text)
        .where(ConversationMessage.conversation_id == conv.id, ConversationMessage.sender == "client")
        .order_by(ConversationMessage.created_at)
    ).all()
    booking = Booking(
        id=uuid.uuid4(), company_id=conv.company_id, client_id=client.id, created_by=user.id, status="inquiry",
        inquiry_text="\n".join(transcript)[-4000:] or None, **fields,
    )
    session.add(booking)
    session.flush()
    session.add(BookingHistory(id=uuid.uuid4(), company_id=conv.company_id, booking_id=booking.id, actor_id=user.id,
                               action="created", detail="Status: inquiry"))
    session.add(BookingHistory(id=uuid.uuid4(), company_id=conv.company_id, booking_id=booking.id, actor_id=user.id,
                               action="from_concierge", detail="Details collected by the WhatsApp concierge (M4), reviewed by staff"))
    conv.client_id = client.id
    conv.booking_id = booking.id
    session.flush()
    return booking

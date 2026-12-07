"""M4 WhatsApp concierge API.

Signed-in routes (owner, manager, staff) manage the knowledge base, the inbox and the settings.
The webhook routes are public: WhatsApp calls them, and they are protected by the secret webhook
key in the address and by the request signature made with the company's app secret.
"""

import json
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_roles
from app.db.session import SessionLocal, set_current_company
from app.models import User
from app.modules.concierge import service, whatsapp
from app.modules.concierge.ai.llm import llm_enabled
from app.modules.concierge.ai.retrieval import rerank
from app.modules.concierge.config import concierge_settings
from app.modules.concierge.models import ConciergeSettings, Conversation, ConversationMessage, KbEntry
from app.modules.concierge.schemas import (
    BookingFromChatIn,
    ConversationDetail,
    ConversationOut,
    KbEntryIn,
    KbEntryOut,
    KbEntryUpdate,
    MessageOut,
    ReplyIn,
    SearchHit,
    SearchIn,
    SettingsIn,
    SettingsOut,
    SimulateIn,
    SimulateOut,
)

router = APIRouter(prefix="/concierge", tags=["M4 concierge"])
webhook_router = APIRouter(prefix="/concierge/webhook", tags=["M4 concierge webhook"])

INBOX = ("owner", "manager", "staff")
MANAGE = ("owner", "manager")


# ---------------------------------------------------------------- helpers

def _settings_out(row: ConciergeSettings) -> SettingsOut:
    return SettingsOut(
        enabled=row.enabled, auto_reply=row.auto_reply, webhook_key=row.webhook_key, verify_token=row.verify_token,
        phone_number_id=row.phone_number_id, display_phone=row.display_phone, welcome_note=row.welcome_note,
        has_access_token=bool(row.access_token), has_app_secret=bool(row.app_secret),
        connected=bool(row.phone_number_id and row.access_token and row.app_secret),
        llm="claude" if llm_enabled() else "off",
        llm_model=concierge_settings.concierge_llm_model if llm_enabled() else None,
    )


def _entry_out(session: Session, entry: KbEntry) -> KbEntryOut:
    count = session.execute(text("SELECT count(*) FROM kb_passages WHERE entry_id = :id"), {"id": entry.id}).scalar()
    return KbEntryOut.model_validate(entry).model_copy(update={"passages": count or 0})


def _message_out(m: ConversationMessage, names: dict) -> MessageOut:
    out = MessageOut.model_validate(m)
    out.staff_name = names.get(m.staff_id)
    return out


def _conversation_out(session: Session, conv: Conversation, last_text: str | None = None) -> ConversationOut:
    out = ConversationOut.model_validate(conv)
    if conv.assigned_to:
        user = session.get(User, conv.assigned_to)
        out.assigned_name = user.full_name if user else None
    out.last_text = last_text
    return out


def _get_conversation(session: Session, conversation_id: uuid.UUID) -> Conversation:
    conv = session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conv


def _detail(session: Session, conv: Conversation) -> ConversationDetail:
    messages = list(
        session.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at, ConversationMessage.direction)
        )
    )
    staff_ids = {m.staff_id for m in messages if m.staff_id}
    names = {u.id: u.full_name for u in session.scalars(select(User).where(User.id.in_(staff_ids)))} if staff_ids else {}
    base = _conversation_out(session, conv)
    return ConversationDetail(**base.model_dump(), messages=[_message_out(m, names) for m in messages])


# ---------------------------------------------------------------- settings (FR44.1, FR44.15)

@router.get("/settings", response_model=SettingsOut)
def read_settings(session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> SettingsOut:
    return _settings_out(service.get_settings(session, user.company_id))


@router.put("/settings", response_model=SettingsOut)
def update_settings(body: SettingsIn, session: Session = Depends(get_session), user: User = Depends(require_roles("owner"))) -> SettingsOut:
    row = service.get_settings(session, user.company_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in ("access_token", "app_secret", "phone_number_id", "display_phone", "welcome_note"):
            value = (value or "").strip() or None
        setattr(row, field, value)
    row.updated_at = datetime.now(timezone.utc)
    try:
        session.flush()
    except Exception as error:  # unique phone number id
        if "concierge_settings_phone_unique" in str(error):
            raise HTTPException(status.HTTP_409_CONFLICT, "This WhatsApp number is already connected to another workspace.") from None
        raise
    return _settings_out(row)


@router.post("/settings/rotate-key", response_model=SettingsOut)
def rotate_webhook_key(session: Session = Depends(get_session), user: User = Depends(require_roles("owner"))) -> SettingsOut:
    """Issue a new webhook address and verify token (the old address stops working)."""
    row = service.get_settings(session, user.company_id)
    row.webhook_key = secrets.token_urlsafe(24)
    row.verify_token = secrets.token_urlsafe(18)
    session.flush()
    return _settings_out(row)


# ---------------------------------------------------------------- knowledge base (FR44.6)

@router.get("/knowledge", response_model=list[KbEntryOut])
def list_entries(session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> list[KbEntryOut]:
    entries = session.scalars(select(KbEntry).order_by(KbEntry.kind, KbEntry.title)).all()
    return [_entry_out(session, e) for e in entries]


@router.post("/knowledge", response_model=KbEntryOut, status_code=status.HTTP_201_CREATED)
def create_entry(body: KbEntryIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> KbEntryOut:
    entry = KbEntry(id=uuid.uuid4(), company_id=user.company_id, created_by=user.id, **body.model_dump())
    session.add(entry)
    session.flush()
    service.index_entry(session, entry)
    session.refresh(entry)
    return _entry_out(session, entry)


@router.patch("/knowledge/{entry_id}", response_model=KbEntryOut)
def update_entry(entry_id: uuid.UUID, body: KbEntryUpdate, session: Session = Depends(get_session), _: User = Depends(require_roles(*MANAGE))) -> KbEntryOut:
    entry = session.get(KbEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found.")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(entry, field, value)
    entry.updated_at = datetime.now(timezone.utc)
    session.flush()
    service.index_entry(session, entry)
    return _entry_out(session, entry)


@router.delete("/knowledge/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles(*MANAGE))) -> Response:
    entry = session.get(KbEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found.")
    session.delete(entry)
    session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/knowledge/search", response_model=list[SearchHit])
def test_search(body: SearchIn, session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> list[SearchHit]:
    """Shows which passages the assistant would use for a question, and their scores.

    Only passages at or above the relevance threshold are returned, the same cut-off the
    assistant uses, so an empty list means "no passage matches" (e.g. small talk like "kya hal ha")."""
    threshold = concierge_settings.concierge_min_similarity
    ranked = [(score, h) for score, h in rerank(body.question, service.search(session, body.question)) if score >= threshold]
    return [
        SearchHit(entry_id=h.entry_id, title=h.title, kind=h.kind, text=h.text, score=round(score, 3), used=i == 0)
        for i, (score, h) in enumerate(ranked[:5])
    ]


# ---------------------------------------------------------------- inbox (FR44.11, FR44.12, FR44.16)

@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    status_filter: str | None = Query(default=None, alias="status", pattern="^(bot|waiting|staff|closed)$"),
    q: str | None = Query(default=None, max_length=100),
    session: Session = Depends(get_session),
    _: User = Depends(require_roles(*INBOX)),
) -> list[ConversationOut]:
    stmt = select(Conversation).order_by(Conversation.last_message_at.desc())
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where((Conversation.client_name.ilike(like)) | (Conversation.client_phone.ilike(like)))
    conversations = list(session.scalars(stmt.limit(200)))
    last: dict = {}
    if conversations:
        rows = session.execute(
            select(ConversationMessage.conversation_id, ConversationMessage.text)
            .where(ConversationMessage.conversation_id.in_([c.id for c in conversations]))
            .order_by(ConversationMessage.conversation_id, ConversationMessage.created_at.desc())
            .distinct(ConversationMessage.conversation_id)
        ).all()
        last = {cid: t for cid, t in rows}
    return [_conversation_out(session, c, last.get(c.id)) for c in conversations]


@router.get("/conversations/summary")
def inbox_summary(session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> dict:
    counts = dict(session.execute(select(Conversation.status, func.count()).group_by(Conversation.status)).all())
    unread = session.scalar(select(func.coalesce(func.sum(Conversation.unread), 0))) or 0
    return {"by_status": counts, "waiting": counts.get("waiting", 0), "unread": int(unread)}


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def read_conversation(conversation_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> ConversationDetail:
    conv = _get_conversation(session, conversation_id)
    conv.unread = 0
    session.flush()
    return _detail(session, conv)


@router.post("/conversations/{conversation_id}/reply", response_model=ConversationDetail)
def reply(conversation_id: uuid.UUID, body: ReplyIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*INBOX))) -> ConversationDetail:
    conv = _get_conversation(session, conversation_id)
    service.staff_reply(session, conv, user, body.text.strip())
    return _detail(session, conv)


@router.post("/conversations/{conversation_id}/take", response_model=ConversationDetail)
def take_over(conversation_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*INBOX))) -> ConversationDetail:
    conv = _get_conversation(session, conversation_id)
    conv.status, conv.assigned_to, conv.unread = "staff", user.id, 0
    session.flush()
    return _detail(session, conv)


@router.post("/conversations/{conversation_id}/release", response_model=ConversationDetail)
def hand_back(conversation_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> ConversationDetail:
    """Give the chat back to the assistant."""
    conv = _get_conversation(session, conversation_id)
    conv.status, conv.handoff_reason, conv.assigned_to = "bot", None, None
    session.flush()
    return _detail(session, conv)


@router.post("/conversations/{conversation_id}/close", response_model=ConversationDetail)
def close(conversation_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles(*INBOX))) -> ConversationDetail:
    conv = _get_conversation(session, conversation_id)
    conv.status, conv.unread = "closed", 0
    session.flush()
    return _detail(session, conv)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles("owner"))) -> Response:
    conv = _get_conversation(session, conversation_id)
    session.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id == conv.id))
    session.delete(conv)
    session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/booking", status_code=status.HTTP_201_CREATED)
def create_booking(
    conversation_id: uuid.UUID, body: BookingFromChatIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))
) -> dict:
    conv = _get_conversation(session, conversation_id)
    if conv.booking_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "A booking was already made from this conversation.")
    booking = service.booking_from_conversation(session, conv, user, body.model_dump())
    return {"booking_id": str(booking.id), "client_id": str(booking.client_id), "status": booking.status}


# ---------------------------------------------------------------- simulator (FR44.14)

@router.post("/simulate", response_model=SimulateOut)
def simulate(body: SimulateIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*INBOX))) -> SimulateOut:
    conv = service.get_conversation(session, user.company_id, "simulator", body.phone, body.name)
    incoming, reply_msg, _ = service.handle_incoming(session, user.company_id, conv, body.text.strip())
    return SimulateOut(
        conversation=_conversation_out(session, conv),
        incoming=_message_out(incoming, {}) if incoming else None,
        reply=_message_out(reply_msg, {}) if reply_msg else None,
    )


@router.get("/metrics")
def model_metrics(_: User = Depends(require_roles(*INBOX))) -> dict:
    return service.get_intents().metrics


# ---------------------------------------------------------------- WhatsApp webhook (FR44.2)

def _lookup(key: str) -> dict | None:
    with SessionLocal() as session, session.begin():
        return service.find_webhook(session, key)


@webhook_router.get("/{key}", response_class=PlainTextResponse)
def verify_webhook(
    key: str,
    mode: str = Query(default="", alias="hub.mode"),
    token: str = Query(default="", alias="hub.verify_token"),
    challenge: str = Query(default="", alias="hub.challenge"),
) -> str:
    """Meta calls this once when the webhook address is saved in the app dashboard."""
    hook = _lookup(key)
    if hook is None or mode != "subscribe" or token != hook["verify_token"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verification failed.")
    return challenge


@webhook_router.post("/{key}")
async def receive_webhook(key: str, request: Request) -> dict:
    raw = await request.body()
    hook = _lookup(key)
    if hook is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown webhook.")
    if not whatsapp.valid_signature(hook["app_secret"], raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    if not hook["enabled"]:
        return {"status": "ignored"}
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body is not JSON.") from None
    handled = 0
    with SessionLocal() as session, session.begin():
        set_current_company(session, hook["company_id"])
        for message in whatsapp.read_messages(payload, hook["phone_number_id"]):
            conv = service.get_conversation(session, hook["company_id"], "whatsapp", message.from_number, message.name)
            incoming, _, _ = service.handle_incoming(
                session, hook["company_id"], conv, message.text, kind=message.kind, wa_message_id=message.wa_message_id or None
            )
            handled += incoming is not None
    return {"status": "ok", "messages": handled}

import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.bookings.schemas import EventType

KbKind = Literal["menu", "package", "terms", "faq", "other"]
Status = Literal["bot", "waiting", "staff", "closed"]


class SettingsOut(BaseModel):
    enabled: bool
    auto_reply: bool
    webhook_key: str
    verify_token: str
    phone_number_id: str | None
    display_phone: str | None
    welcome_note: str | None
    has_access_token: bool
    has_app_secret: bool
    connected: bool
    llm: str
    llm_model: str | None


class SettingsIn(BaseModel):
    enabled: bool | None = None
    auto_reply: bool | None = None
    phone_number_id: str | None = Field(default=None, max_length=40, pattern=r"^\d*$")
    display_phone: str | None = Field(default=None, max_length=30)
    welcome_note: str | None = Field(default=None, max_length=600)
    # Write-only. An empty string clears the saved value; leaving it out keeps it.
    access_token: str | None = Field(default=None, max_length=1000)
    app_secret: str | None = Field(default=None, max_length=200)


class KbEntryIn(BaseModel):
    kind: KbKind
    title: str = Field(min_length=2, max_length=120)
    body: str = Field(min_length=5, max_length=8000)
    is_active: bool = True


class KbEntryUpdate(BaseModel):
    kind: KbKind | None = None
    title: str | None = Field(default=None, min_length=2, max_length=120)
    body: str | None = Field(default=None, min_length=5, max_length=8000)
    is_active: bool | None = None


class KbEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    title: str
    body: str
    is_active: bool
    passages: int = 0
    created_at: datetime
    updated_at: datetime


class SearchIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class SearchHit(BaseModel):
    entry_id: str
    title: str
    kind: str
    text: str
    score: float
    used: bool


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    direction: str
    sender: str
    staff_name: str | None = None
    text: str
    language: str | None
    intent: str | None
    intent_confidence: float | None
    analysis: dict | None
    delivery: str
    delivery_error: str | None
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: str
    client_phone: str
    client_name: str | None
    client_id: uuid.UUID | None
    status: str
    handoff_reason: str | None
    assigned_to: uuid.UUID | None
    assigned_name: str | None = None
    language: str | None
    details: dict
    opted_out: bool
    unread: int
    booking_id: uuid.UUID | None
    last_message_at: datetime
    last_client_message_at: datetime | None
    created_at: datetime
    last_text: str | None = None


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class SimulateIn(BaseModel):
    phone: str = Field(default="+920000000000", min_length=8, max_length=20, pattern=r"^\+?[\d\s\-]+$")
    name: str | None = Field(default=None, max_length=80)
    text: str = Field(min_length=1, max_length=4000)


class SimulateOut(BaseModel):
    conversation: ConversationOut
    incoming: MessageOut | None
    reply: MessageOut | None


class BookingFromChatIn(BaseModel):
    client_name: str | None = Field(default=None, min_length=2, max_length=120)
    event_type: EventType
    event_date: date
    start_time: time | None = None
    venue: str = Field(min_length=2, max_length=300)
    guest_count: int = Field(gt=0, le=100000)
    menu: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)

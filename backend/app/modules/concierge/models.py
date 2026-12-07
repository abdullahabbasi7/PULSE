import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKeyConstraint, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TenantMixin

KB_KINDS = ("menu", "package", "terms", "faq", "other")
STATUSES = ("bot", "waiting", "staff", "closed")


class ConciergeSettings(IdMixin, TenantMixin, Base):
    __tablename__ = "concierge_settings"

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    auto_reply: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    webhook_key: Mapped[str] = mapped_column(Text, nullable=False)
    verify_token: Mapped[str] = mapped_column(Text, nullable=False)
    phone_number_id: Mapped[str | None] = mapped_column(Text)
    display_phone: Mapped[str | None] = mapped_column(Text)
    access_token: Mapped[str | None] = mapped_column(Text)
    app_secret: Mapped[str | None] = mapped_column(Text)
    welcome_note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class KbEntry(IdMixin, TenantMixin, Base):
    __tablename__ = "kb_entries"
    __table_args__ = (ForeignKeyConstraint(["created_by", "company_id"], ["users.id", "users.company_id"]),)

    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# kb_passages holds a pgvector column; it is written and searched with SQL in service.py.


class Conversation(IdMixin, TenantMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(["client_id", "company_id"], ["clients.id", "clients.company_id"]),
        ForeignKeyConstraint(["assigned_to", "company_id"], ["users.id", "users.company_id"]),
        ForeignKeyConstraint(["booking_id", "company_id"], ["bookings.id", "bookings.company_id"]),
    )

    channel: Mapped[str] = mapped_column(Text, nullable=False, default="whatsapp")
    client_phone: Mapped[str] = mapped_column(Text, nullable=False)
    client_name: Mapped[str | None] = mapped_column(Text)
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="bot")
    handoff_reason: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    language: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    opted_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    unread: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_client_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConversationMessage(IdMixin, TenantMixin, Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        ForeignKeyConstraint(["conversation_id", "company_id"], ["conversations.id", "conversations.company_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["staff_id", "company_id"], ["users.id", "users.company_id"]),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    sender: Mapped[str] = mapped_column(Text, nullable=False)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(Text)
    intent_confidence: Mapped[float | None] = mapped_column(Float)
    analysis: Mapped[dict | None] = mapped_column(JSONB)
    wa_message_id: Mapped[str | None] = mapped_column(Text)
    delivery: Mapped[str] = mapped_column(Text, nullable=False, default="received")
    delivery_error: Mapped[str | None] = mapped_column(Text)

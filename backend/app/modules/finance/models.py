"""M5 Financial Ledger tables. See migrations/versions/0009_finance.py."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKeyConstraint, LargeBinary, Numeric, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TenantMixin

# Entry type -> money in or out.
KINDS: dict[str, str] = {
    "client_payment": "in",
    "client_refund": "out",
    "supplier_bill": "out",
    "wage": "out",
    "salary": "out",
    "staff_advance": "out",
    "fuel": "out",
    "petty_cash": "out",
    "other_income": "in",
    "other_expense": "out",
}
KIND_LABELS = {
    "client_payment": "Client payment",
    "client_refund": "Client refund",
    "supplier_bill": "Supplier bill",
    "wage": "Wage",
    "salary": "Salary",
    "staff_advance": "Staff advance",
    "fuel": "Fuel",
    "petty_cash": "Petty cash",
    "other_income": "Other income",
    "other_expense": "Other expense",
}
CLIENT_KINDS = ("client_payment", "client_refund")
STAFF_KINDS = ("wage", "salary", "staff_advance")
CLAIM_KINDS = ("fuel", "petty_cash", "other_expense")
METHODS = ("cash", "bank_transfer", "card", "cheque", "mobile_wallet", "other")


class FinanceSettings(IdMixin, TenantMixin, Base):
    __tablename__ = "finance_settings"

    currency: Mapped[str] = mapped_column(Text, nullable=False)


class LedgerReceipt(IdMixin, TenantMixin, Base):
    __tablename__ = "ledger_receipts"
    __table_args__ = (ForeignKeyConstraint(["uploaded_by", "company_id"], ["users.id", "users.company_id"]),)

    image: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ocr: Mapped[dict | None] = mapped_column(JSONB)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LedgerEntry(IdMixin, TenantMixin, Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(["booking_id", "company_id"], ["bookings.id", "bookings.company_id"]),
        ForeignKeyConstraint(["client_id", "company_id"], ["clients.id", "clients.company_id"]),
        ForeignKeyConstraint(["staff_id", "company_id"], ["staff_members.id", "staff_members.company_id"]),
        ForeignKeyConstraint(["receipt_id", "company_id"], ["ledger_receipts.id", "ledger_receipts.company_id"]),
        ForeignKeyConstraint(["submitted_by", "company_id"], ["users.id", "users.company_id"]),
        ForeignKeyConstraint(["reviewed_by", "company_id"], ["users.id", "users.company_id"]),
        ForeignKeyConstraint(["anomaly_reviewed_by", "company_id"], ["users.id", "users.company_id"]),
    )

    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 3), nullable=False)
    method: Mapped[str] = mapped_column(Text, nullable=False, default="cash")
    reference: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    bank_name: Mapped[str | None] = mapped_column(Text)  # bank transfers and wallets: the company's bank or wallet
    bank_charges: Mapped[Decimal | None] = mapped_column(Numeric(16, 3))  # fee the bank charged, if any
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    party_name: Mapped[str | None] = mapped_column(Text)
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="posted")
    submitted_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    void_reason: Mapped[str | None] = mapped_column(Text)
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    anomaly_reasons: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    anomaly_status: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    anomaly_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    anomaly_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    anomaly_note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LedgerHistory(IdMixin, TenantMixin, Base):
    __tablename__ = "ledger_history"
    __table_args__ = (
        ForeignKeyConstraint(["entry_id", "company_id"], ["ledger_entries.id", "ledger_entries.company_id"]),
        ForeignKeyConstraint(["actor_id", "company_id"], ["users.id", "users.company_id"]),
    )

    entry_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)

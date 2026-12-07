import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Kind = Literal["client_payment", "client_refund", "supplier_bill", "wage", "salary", "staff_advance", "fuel",
               "petty_cash", "other_income", "other_expense"]
ClaimKind = Literal["fuel", "petty_cash", "other_expense"]
Method = Literal["cash", "bank_transfer", "card", "cheque", "mobile_wallet", "other"]
Amount = Decimal


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


class SettingsIn(BaseModel):
    currency: str = Field(pattern=r"^[A-Za-z]{3}$")

    @field_validator("currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class SettingsOut(BaseModel):
    currency: str
    is_set: bool
    kinds: dict[str, str]
    directions: dict[str, str]


class EntryFields(BaseModel):
    entry_date: date
    amount: Amount = Field(gt=0, le=Decimal("1000000000000"), max_digits=16, decimal_places=3)
    method: Method = "cash"
    reference: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    bank_name: str | None = Field(default=None, max_length=80)
    bank_charges: Amount | None = Field(default=None, ge=0, le=Decimal("100000000"), max_digits=16, decimal_places=3)
    booking_id: uuid.UUID | None = None
    receipt_id: uuid.UUID | None = None
    ocr_used: bool = False

    @field_validator("reference", "description", "bank_name")
    @classmethod
    def _tidy(cls, v: str | None) -> str | None:
        return _clean(v)


class EntryIn(EntryFields):
    kind: Kind
    staff_id: uuid.UUID | None = None
    party_name: str | None = Field(default=None, max_length=120)

    @field_validator("party_name")
    @classmethod
    def _party(cls, v: str | None) -> str | None:
        v = _clean(v)
        if v is not None and len(v) < 2:
            raise ValueError("Enter the supplier or person's name (at least 2 letters).")
        return v


class EntryUpdate(BaseModel):
    entry_date: date | None = None
    amount: Amount | None = Field(default=None, gt=0, le=Decimal("1000000000000"), max_digits=16, decimal_places=3)
    method: Method | None = None
    reference: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    bank_name: str | None = Field(default=None, max_length=80)
    bank_charges: Amount | None = Field(default=None, ge=0, le=Decimal("100000000"), max_digits=16, decimal_places=3)
    booking_id: uuid.UUID | None = None
    staff_id: uuid.UUID | None = None
    party_name: str | None = Field(default=None, max_length=120)
    receipt_id: uuid.UUID | None = None

    @field_validator("reference", "description", "party_name", "bank_name")
    @classmethod
    def _tidy(cls, v: str | None) -> str | None:
        return _clean(v)


class ClaimIn(EntryFields):
    kind: ClaimKind


class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class ReviewIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


class AnomalyReviewIn(BaseModel):
    status: Literal["cleared", "confirmed"]
    note: str | None = Field(default=None, max_length=300)


class EntryOut(BaseModel):
    id: uuid.UUID
    entry_date: date
    kind: str
    kind_label: str
    direction: str
    amount: Amount
    method: str
    reference: str | None
    description: str | None
    bank_name: str | None = None
    bank_charges: Amount | None = None
    booking_id: uuid.UUID | None
    booking_label: str | None
    client_id: uuid.UUID | None
    staff_id: uuid.UUID | None
    party_name: str | None
    party: str  # who the money went to or came from, for display
    receipt_id: uuid.UUID | None
    ocr_used: bool
    status: str
    submitted_by: uuid.UUID
    submitted_by_name: str | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    review_note: str | None
    void_reason: str | None
    anomaly_score: float | None
    anomaly_reasons: list[str]
    anomaly_status: str
    anomaly_note: str | None
    created_at: datetime
    updated_at: datetime


class HistoryOut(BaseModel):
    action: str
    detail: str | None
    actor_name: str | None
    created_at: datetime


class EntryDetail(EntryOut):
    history: list[HistoryOut]


class ScanIn(BaseModel):
    image: str = Field(min_length=30, max_length=9_000_000)


class ScanOut(BaseModel):
    receipt_id: uuid.UUID
    total: Decimal | None
    date: date | None
    vendor: str | None
    currency: str | None
    currency_matches: bool | None
    kind: str
    confidence: float
    text: list[str]
    seconds: float
    payer: str | None = None  # transfer slips: who sent the money ("Sending from")
    payee: str | None = None  # ...and who received it ("Sending to")
    method: str | None = None  # cash, bank_transfer, card, cheque or mobile_wallet, when the receipt says
    reference: str | None = None  # transaction reference or ID
    payer_bank: str | None = None  # bank or wallet of the sender
    payee_bank: str | None = None  # ...and of the receiver
    bank_charges: Amount | None = None  # "Transaction fee" / "Charges" on the slip
    bank_out: str | None = None  # the company's bank when this is money out (the sender's side)
    bank_in: str | None = None  # ...and when it is money in (the receiver's side)
    bank_source_out: str | None = None  # receipt | account | recent: how bank_out was found
    bank_source_in: str | None = None
    direction: str | None = None  # in or out, decided from the sender on a transfer slip
    direction_reason: str | None = None


class KindTotal(BaseModel):
    kind: str
    label: str
    direction: str
    total: Decimal
    count: int


class Summary(BaseModel):
    currency: str
    date_from: date
    date_to: date
    money_in: Decimal
    money_out: Decimal
    net: Decimal
    by_kind: list[KindTotal]
    pending_claims: int
    open_flags: int


class Balance(BaseModel):
    booking_id: uuid.UUID
    booking_label: str
    client_name: str
    client_phone: str | None
    event_date: date
    status: str
    quoted: Decimal
    loss_charge: Decimal = Decimal(0)  # broken or lost items billed from Inventory, owed on top of the quote
    loss_charge_note: str | None = None
    received: Decimal
    due: Decimal
    state: Literal["paid", "part_paid", "unpaid", "overpaid"]
    overdue: bool
    reminder: str | None
    whatsapp_url: str | None


class Statement(BaseModel):
    booking_id: uuid.UUID
    booking_label: str
    currency: str
    guest_count: int
    quoted: Decimal | None
    income: Decimal
    expenses: Decimal
    profit: Decimal
    margin: float | None
    cost_per_guest: Decimal | None
    by_kind: list[KindTotal]
    entries: list[EntryOut]


class WageDue(BaseModel):
    staff_id: uuid.UUID
    full_name: str
    designation: str
    days_present: int
    daily_wage: Decimal
    earned: Decimal
    paid: Decimal
    due: Decimal

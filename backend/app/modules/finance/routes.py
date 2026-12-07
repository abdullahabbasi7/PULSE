"""M5 Financial Ledger with OCR & Anomaly Detection API. Requirements: docs/m5-finance-ledger.md."""

import csv
import io
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_roles
from app.core.ai_cache import get_model
from app.core.clock import company_today, company_zone
from app.core.config import settings
from app.models import Company, User
from app.modules.attendance.models import AttendanceLog, StaffMember
from app.modules.bookings.models import Booking, Client
from app.modules.finance.ai import anomaly as anomaly_ai
from app.modules.finance.ai import receipt as receipt_ai
from app.modules.finance.models import (
    CLAIM_KINDS,
    CLIENT_KINDS,
    KIND_LABELS,
    KINDS,
    STAFF_KINDS,
    FinanceSettings,
    LedgerEntry,
    LedgerHistory,
    LedgerReceipt,
)
from app.modules.finance.schemas import (
    AnomalyReviewIn,
    Balance,
    ClaimIn,
    EntryDetail,
    EntryIn,
    EntryOut,
    EntryUpdate,
    HistoryOut,
    KindTotal,
    ReviewIn,
    ScanIn,
    ScanOut,
    SettingsIn,
    SettingsOut,
    Statement,
    Summary,
    VoidIn,
    WageDue,
)

router = APIRouter(prefix="/finance", tags=["M5 finance"])

FIN = ("owner", "manager", "accounts")  # see and run the ledger
CONTROL = ("owner", "accounts")  # void entries, set the currency
EVERYONE = ("owner", "manager", "accounts", "staff", "driver")
COUNTED = ("posted",)  # statuses that count in totals
LIVE = ("posted", "pending")  # statuses the anomaly detector compares against
ZERO = Decimal(0)

# Suggested currency from the company's time zone (the owner can change it).
ZONE_CURRENCY = {
    "Asia/Karachi": "PKR", "Asia/Dubai": "AED", "Asia/Riyadh": "SAR", "Asia/Qatar": "QAR", "Asia/Kuwait": "KWD",
    "Asia/Muscat": "OMR", "Asia/Bahrain": "BHD", "Asia/Kolkata": "INR", "Asia/Calcutta": "INR", "Asia/Dhaka": "BDT",
    "Asia/Kuala_Lumpur": "MYR", "Asia/Singapore": "SGD", "Europe/London": "GBP", "Europe/Istanbul": "TRY",
    "Africa/Cairo": "EGP", "Australia/Sydney": "AUD", "America/Toronto": "CAD", "Asia/Tokyo": "JPY",
}


def get_detector() -> anomaly_ai.AnomalyDetector:
    path = Path(settings.ai_model_dir) / anomaly_ai.MODEL_FILE
    return get_model("finance_anomaly", lambda: anomaly_ai.AnomalyDetector.load(path), anomaly_ai.train_and_save)


def get_receipt_reader() -> receipt_ai.ReceiptReader:
    path = Path(settings.ai_model_dir) / receipt_ai.MODEL_FILE
    return get_model("receipt_reader", lambda: receipt_ai.ReceiptReader.load(path), receipt_ai.train_and_save)


# ---------------------------------------------------------------- helpers

def _currency(session: Session, company_id: uuid.UUID) -> tuple[str, bool]:
    row = session.scalar(select(FinanceSettings))
    if row:
        return row.currency, True
    company = session.get(Company, company_id)
    if company and company.timezone in ZONE_CURRENCY:
        return ZONE_CURRENCY[company.timezone], False
    if company and company.timezone.startswith("Europe/"):
        return "EUR", False
    return "USD", False


def _booking_label(booking: Booking, client: Client | None) -> str:
    who = client.name if client else "Client"
    return f"{who} · {booking.event_type.replace('_', ' ').title()} · {booking.event_date:%d %b %Y}"


class _Names:
    """Looks up the people and bookings an entry refers to, a few queries per page."""

    def __init__(self, session: Session, entries: list[LedgerEntry]):
        user_ids = {u for e in entries for u in (e.submitted_by, e.reviewed_by, e.anomaly_reviewed_by) if u}
        self.users = {u.id: u.full_name for u in session.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
        staff_ids = {e.staff_id for e in entries if e.staff_id}
        self.staff = ({s.id: s.full_name for s in session.scalars(select(StaffMember).where(StaffMember.id.in_(staff_ids)))}
                      if staff_ids else {})
        booking_ids = {e.booking_id for e in entries if e.booking_id}
        bookings = list(session.scalars(select(Booking).where(Booking.id.in_(booking_ids)))) if booking_ids else []
        client_ids = {e.client_id for e in entries if e.client_id} | {b.client_id for b in bookings}
        self.clients = {c.id: c for c in session.scalars(select(Client).where(Client.id.in_(client_ids)))} if client_ids else {}
        self.bookings = {b.id: _booking_label(b, self.clients.get(b.client_id)) for b in bookings}

    def party(self, e: LedgerEntry) -> str:
        if e.staff_id and e.staff_id in self.staff:
            return self.staff[e.staff_id]
        if e.client_id and e.client_id in self.clients:
            return self.clients[e.client_id].name
        if e.party_name:
            return e.party_name
        return self.users.get(e.submitted_by, "—")

    def out(self, e: LedgerEntry) -> EntryOut:
        return EntryOut(
            id=e.id, entry_date=e.entry_date, kind=e.kind, kind_label=KIND_LABELS[e.kind], direction=e.direction,
            amount=e.amount, method=e.method, reference=e.reference, description=e.description, bank_name=e.bank_name,
            bank_charges=e.bank_charges, booking_id=e.booking_id,
            booking_label=self.bookings.get(e.booking_id) if e.booking_id else None, client_id=e.client_id,
            staff_id=e.staff_id, party_name=e.party_name, party=self.party(e), receipt_id=e.receipt_id, ocr_used=e.ocr_used,
            status=e.status, submitted_by=e.submitted_by, submitted_by_name=self.users.get(e.submitted_by),
            reviewed_by_name=self.users.get(e.reviewed_by) if e.reviewed_by else None, reviewed_at=e.reviewed_at,
            review_note=e.review_note, void_reason=e.void_reason, anomaly_score=e.anomaly_score,
            anomaly_reasons=list(e.anomaly_reasons or []), anomaly_status=e.anomaly_status, anomaly_note=e.anomaly_note,
            created_at=e.created_at, updated_at=e.updated_at,
        )


def _outs(session: Session, entries: list[LedgerEntry]) -> list[EntryOut]:
    names = _Names(session, entries)
    return [names.out(e) for e in entries]


def _log(session: Session, entry: LedgerEntry, actor: User, action: str, detail: str | None = None) -> None:
    session.add(LedgerHistory(id=uuid.uuid4(), company_id=entry.company_id, entry_id=entry.id, actor_id=actor.id,
                              action=action, detail=detail))


def _entry(session: Session, entry_id: uuid.UUID, lock: bool = False) -> LedgerEntry:
    entry = session.get(LedgerEntry, entry_id, with_for_update=lock)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ledger entry not found.")
    return entry


def _check_date(session: Session, user: User, day: date) -> None:
    if day > company_today(session, user.company_id) + timedelta(days=1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The entry date cannot be in the future.")
    if day < date(2000, 1, 1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Check the entry date.")


def _check_links(session: Session, entry: LedgerEntry) -> None:
    """Validates and fills in who the entry is about (FR45.3)."""
    booking = session.get(Booking, entry.booking_id) if entry.booking_id else None
    if entry.booking_id and booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Booking not found.")
    if entry.staff_id and session.get(StaffMember, entry.staff_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff member not found.")
    if entry.kind in CLIENT_KINDS:
        if booking is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose the booking this client payment is for.")
        entry.client_id = booking.client_id
    else:
        entry.client_id = None
    if entry.kind in STAFF_KINDS and not entry.staff_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose the staff member this is paid to.")
    if not (entry.booking_id or entry.client_id or entry.staff_id or entry.party_name):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Say who this is for: pick an event or a staff member, or type the supplier's name.")
    if entry.receipt_id:
        if session.get(LedgerReceipt, entry.receipt_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Receipt photo not found.")
        used = session.scalar(select(LedgerEntry.id).where(LedgerEntry.receipt_id == entry.receipt_id, LedgerEntry.id != entry.id))
        if used:
            raise HTTPException(status.HTTP_409_CONFLICT, "This receipt photo is already attached to another entry.")


def _party_key(e: LedgerEntry) -> str | None:
    if e.staff_id:
        return f"staff:{e.staff_id}"
    if e.client_id:
        return f"client:{e.client_id}"
    if e.party_name:
        return "party:" + re.sub(r"\s+", " ", e.party_name.strip().lower())
    return None


def _score(session: Session, entry: LedgerEntry, names: _Names | None = None) -> None:
    """Scores an entry against the company's other entries of the same type (FR45.15 to FR45.18)."""
    zone = company_zone(session, entry.company_id)
    rows = session.execute(
        select(LedgerEntry, Booking.guest_count, Booking.event_date)
        .outerjoin(Booking, Booking.id == LedgerEntry.booking_id)
        .where(LedgerEntry.kind == entry.kind, LedgerEntry.status.in_(LIVE), LedgerEntry.id != entry.id)
        .where(LedgerEntry.anomaly_status != "confirmed")
    ).all()
    key = _party_key(entry)
    same_kind, same_party = [], []
    for other, guests, event_day in rows:
        rec = anomaly_ai.Rec(other.kind, float(other.amount), other.entry_date, _party_key(other), guests, event_day,
                             booking=str(other.booking_id) if other.booking_id else None)
        same_kind.append(rec)
        if key and rec.party == key:
            same_party.append(rec)

    booking = session.get(Booking, entry.booking_id) if entry.booking_id else None
    overpaid = 0.0
    if entry.kind == "client_payment" and booking and booking.quoted_amount:
        received = _received(session, [booking.id]).get(booking.id, ZERO)
        if entry.status != "posted":
            received += entry.amount
        billed = booking.quoted_amount + (booking.loss_charge or ZERO)  # quote plus any breakage charge
        overpaid = float(received / billed) - 1 if billed > 0 else 0.0
    created = entry.created_at or datetime.now(timezone.utc)
    names = names or _Names(session, [entry])
    rec = anomaly_ai.Rec(
        entry.kind, float(entry.amount), entry.entry_date, key, booking.guest_count if booking else None,
        booking.event_date if booking else None, created.astimezone(zone).hour, entry.receipt_id is not None,
        overpaid, booking=str(entry.booking_id) if entry.booking_id else None, party_label=names.party(entry),
    )
    result = get_detector().score(rec, same_kind, same_party)
    entry.anomaly_score = result.score
    entry.anomaly_reasons = result.reasons
    if result.flagged and entry.anomaly_status in ("none", "cleared"):
        entry.anomaly_status = "flagged"
    elif not result.flagged and entry.anomaly_status == "flagged":
        entry.anomaly_status = "none"


def _received(session: Session, booking_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Client payments minus refunds, per booking (posted entries only)."""
    out: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    if not booking_ids:
        return out
    for booking_id, kind, total in session.execute(
        select(LedgerEntry.booking_id, LedgerEntry.kind, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.booking_id.in_(booking_ids), LedgerEntry.kind.in_(CLIENT_KINDS), LedgerEntry.status.in_(COUNTED))
        .group_by(LedgerEntry.booking_id, LedgerEntry.kind)
    ):
        out[booking_id] += total if kind == "client_payment" else -total
    return out


def _date_range(session: Session, user: User, date_from: date | None, date_to: date | None, max_days: int = 366):
    today = company_today(session, user.company_id)
    date_to = date_to or today
    date_from = date_from or date_to.replace(day=1)
    if date_to < date_from or (date_to - date_from).days > max_days:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a date range of up to one year.")
    return date_from, date_to


def _by_kind(rows) -> list[KindTotal]:
    return [KindTotal(kind=k, label=KIND_LABELS[k], direction=KINDS[k], total=t, count=n)
            for k, t, n in sorted(rows, key=lambda r: (KINDS[r[0]], -r[1]))]


# ---------------------------------------------------------------- settings

@router.get("/settings", response_model=SettingsOut)
def get_settings(session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> SettingsOut:
    currency, is_set = _currency(session, user.company_id)
    return SettingsOut(currency=currency, is_set=is_set, kinds=KIND_LABELS, directions=KINDS)


@router.put("/settings", response_model=SettingsOut)
def set_settings(body: SettingsIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*CONTROL))) -> SettingsOut:
    row = session.scalar(select(FinanceSettings))
    if row is None:
        session.add(FinanceSettings(id=uuid.uuid4(), company_id=user.company_id, currency=body.currency))
    else:
        row.currency = body.currency
    session.flush()
    return SettingsOut(currency=body.currency, is_set=True, kinds=KIND_LABELS, directions=KINDS)


# ---------------------------------------------------------------- choices

@router.get("/bookings")
def booking_choices(session: Session = Depends(get_session), user: User = Depends(require_roles(*FIN))) -> list[dict]:
    """Bookings from six months back to three months ahead, for linking entries to events.
    (Accounts staff cannot open the bookings module itself.)"""
    today = company_today(session, user.company_id)
    rows = session.execute(
        select(Booking, Client).join(Client, Client.id == Booking.client_id)
        .where(Booking.event_date >= today - timedelta(days=180), Booking.event_date <= today + timedelta(days=90))
        .order_by(Booking.event_date.desc())
    ).all()
    return [{"id": b.id, "label": _booking_label(b, c), "status": b.status, "event_date": b.event_date,
             "quoted_amount": b.quoted_amount} for b, c in rows]


# ---------------------------------------------------------------- entries

@router.get("/entries", response_model=list[EntryOut])
def list_entries(
    date_from: date | None = None,
    date_to: date | None = None,
    kind: str | None = None,
    entry_status: str | None = Query(default=None, alias="status"),
    booking_id: uuid.UUID | None = None,
    flagged: bool = False,
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=300, le=1000),
    session: Session = Depends(get_session),
    _: User = Depends(require_roles(*FIN)),
) -> list[EntryOut]:
    stmt = select(LedgerEntry).order_by(LedgerEntry.entry_date.desc(), LedgerEntry.created_at.desc()).limit(limit)
    if date_from:
        stmt = stmt.where(LedgerEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(LedgerEntry.entry_date <= date_to)
    if kind:
        stmt = stmt.where(LedgerEntry.kind == kind)
    if entry_status:
        stmt = stmt.where(LedgerEntry.status == entry_status)
    if booking_id:
        stmt = stmt.where(LedgerEntry.booking_id == booking_id)
    if flagged:
        stmt = stmt.where(LedgerEntry.anomaly_status == "flagged", LedgerEntry.status.in_(LIVE))
    if q and q.strip():
        like = f"%{q.strip()}%"
        staff = select(StaffMember.id).where(StaffMember.full_name.ilike(like))
        clients = select(Client.id).where(Client.name.ilike(like))
        stmt = stmt.where(or_(LedgerEntry.party_name.ilike(like), LedgerEntry.description.ilike(like),
                              LedgerEntry.reference.ilike(like), LedgerEntry.staff_id.in_(staff), LedgerEntry.client_id.in_(clients)))
    return _outs(session, list(session.scalars(stmt)))


@router.post("/entries", response_model=EntryOut, status_code=status.HTTP_201_CREATED)
def create_entry(body: EntryIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*FIN))) -> EntryOut:
    """Record money received or paid (FR45.1 to FR45.5)."""
    _check_date(session, user, body.entry_date)
    entry = LedgerEntry(
        id=uuid.uuid4(), company_id=user.company_id, direction=KINDS[body.kind], status="posted", submitted_by=user.id,
        anomaly_reasons=[], anomaly_status="none", **body.model_dump(),
    )
    _check_links(session, entry)
    session.add(entry)
    session.flush()
    session.refresh(entry)
    names = _Names(session, [entry])
    _score(session, entry, names)
    _log(session, entry, user, "created", f"{KIND_LABELS[entry.kind]} {entry.amount:,.2f}")
    if entry.anomaly_status == "flagged":
        _log(session, entry, user, "flagged", " ".join(entry.anomaly_reasons))
    session.flush()
    return names.out(entry)


@router.get("/entries/{entry_id}", response_model=EntryDetail)
def get_entry(entry_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> EntryDetail:
    entry = _entry(session, entry_id)
    if user.role not in FIN and entry.submitted_by != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ledger entry not found.")
    history = session.execute(
        select(LedgerHistory, User.full_name).outerjoin(User, User.id == LedgerHistory.actor_id)
        .where(LedgerHistory.entry_id == entry.id).order_by(LedgerHistory.created_at)
    ).all()
    out = _Names(session, [entry]).out(entry)
    return EntryDetail(**out.model_dump(), history=[
        HistoryOut(action=h.action, detail=h.detail, actor_name=name, created_at=h.created_at) for h, name in history
    ])


@router.patch("/entries/{entry_id}", response_model=EntryOut)
def update_entry(entry_id: uuid.UUID, body: EntryUpdate, session: Session = Depends(get_session),
                 user: User = Depends(require_roles(*FIN))) -> EntryOut:
    entry = _entry(session, entry_id, lock=True)
    if entry.status in ("void", "rejected"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"This entry is {entry.status} and cannot be changed.")
    changes = body.model_dump(exclude_unset=True)
    if "entry_date" in changes and changes["entry_date"] is not None:
        _check_date(session, user, changes["entry_date"])
    diff = []
    for field, value in changes.items():
        if field in ("entry_date", "amount", "method") and value is None:
            continue
        old = getattr(entry, field)
        if old != value:
            diff.append(f"{field.replace('_', ' ')}: {old if old is not None else '—'} → {value if value is not None else '—'}")
            setattr(entry, field, value)
    if not diff:
        return _Names(session, [entry]).out(entry)
    _check_links(session, entry)
    entry.updated_at = datetime.now(timezone.utc)
    names = _Names(session, [entry])
    _score(session, entry, names)
    _log(session, entry, user, "edited", "; ".join(diff))
    session.flush()
    return names.out(entry)


@router.post("/entries/{entry_id}/void", response_model=EntryOut)
def void_entry(entry_id: uuid.UUID, body: VoidIn, session: Session = Depends(get_session),
               user: User = Depends(require_roles(*CONTROL))) -> EntryOut:
    """Entries are never deleted: a wrong one is voided with a reason (FR45.6)."""
    entry = _entry(session, entry_id, lock=True)
    if entry.status == "void":
        raise HTTPException(status.HTTP_409_CONFLICT, "This entry is already void.")
    entry.status = "void"
    entry.void_reason = body.reason.strip()
    entry.updated_at = datetime.now(timezone.utc)
    _log(session, entry, user, "voided", entry.void_reason)
    session.flush()
    return _Names(session, [entry]).out(entry)


@router.post("/entries/{entry_id}/review", response_model=EntryOut)
def review_claim(entry_id: uuid.UUID, body: ReviewIn, session: Session = Depends(get_session),
                 user: User = Depends(require_roles(*FIN))) -> EntryOut:
    """Approve or reject a staff claim (FR45.9)."""
    entry = _entry(session, entry_id, lock=True)
    if entry.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only pending claims can be approved or rejected.")
    if entry.submitted_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot approve or reject your own claim.")
    if not body.approve and not (body.note and body.note.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Say why the claim is rejected.")
    entry.status = "posted" if body.approve else "rejected"
    entry.reviewed_by, entry.reviewed_at = user.id, datetime.now(timezone.utc)
    entry.review_note = (body.note or "").strip() or None
    entry.updated_at = entry.reviewed_at
    _log(session, entry, user, "approved" if body.approve else "rejected", entry.review_note)
    session.flush()
    return _Names(session, [entry]).out(entry)


@router.post("/entries/{entry_id}/anomaly", response_model=EntryOut)
def review_anomaly(entry_id: uuid.UUID, body: AnomalyReviewIn, session: Session = Depends(get_session),
                   user: User = Depends(require_roles(*FIN))) -> EntryOut:
    """Mark a flagged entry as cleared (normal) or confirmed (a real problem) (FR45.17)."""
    entry = _entry(session, entry_id, lock=True)
    if entry.anomaly_status == "none":
        raise HTTPException(status.HTTP_409_CONFLICT, "This entry is not flagged.")
    entry.anomaly_status = body.status
    entry.anomaly_reviewed_by, entry.anomaly_reviewed_at = user.id, datetime.now(timezone.utc)
    entry.anomaly_note = (body.note or "").strip() or None
    _log(session, entry, user, f"flag {body.status}", entry.anomaly_note)
    session.flush()
    return _Names(session, [entry]).out(entry)


# ---------------------------------------------------------------- staff claims

def _own_staff(session: Session, user: User) -> StaffMember | None:
    return session.scalar(select(StaffMember).where(StaffMember.user_id == user.id))


@router.post("/claims", response_model=EntryOut, status_code=status.HTTP_201_CREATED)
def submit_claim(body: ClaimIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> EntryOut:
    """Fuel, petty cash and other expense claims from anyone, pending approval (FR45.8)."""
    _check_date(session, user, body.entry_date)
    member = _own_staff(session, user)
    entry = LedgerEntry(
        id=uuid.uuid4(), company_id=user.company_id, direction="out", status="pending", submitted_by=user.id,
        staff_id=member.id if member else None, party_name=None if member else user.full_name,
        anomaly_reasons=[], anomaly_status="none", **body.model_dump(),
    )
    _check_links(session, entry)
    session.add(entry)
    session.flush()
    session.refresh(entry)
    names = _Names(session, [entry])
    _score(session, entry, names)
    _log(session, entry, user, "claimed", f"{KIND_LABELS[entry.kind]} {entry.amount:,.2f}")
    session.flush()
    return names.out(entry)


@router.get("/claims/mine", response_model=list[EntryOut])
def my_claims(session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> list[EntryOut]:
    stmt = (select(LedgerEntry).where(LedgerEntry.submitted_by == user.id, LedgerEntry.kind.in_(CLAIM_KINDS))
            .order_by(LedgerEntry.created_at.desc()).limit(200))
    outs = _outs(session, list(session.scalars(stmt)))
    for o in outs:  # staff see the decision, not the detector's reasoning
        o.anomaly_score, o.anomaly_reasons, o.anomaly_status, o.anomaly_note = None, [], "none", None
    return outs


# ---------------------------------------------------------------- receipts (OCR)

def _transfer_direction(session: Session, user: User, fields) -> tuple[str | None, str | None]:
    """Who is "us" on a transfer slip: the company name, the names of its people, and the accounts
    it used on earlier scanned transfers (our account is the sender on money out, the receiver on money in)."""
    if not (fields.payer or fields.payee):
        return None, None
    names = [session.get(Company, user.company_id).name]
    names += list(session.scalars(select(User.full_name).where(User.company_id == user.company_id)))
    rows = session.execute(
        select(LedgerEntry.direction, LedgerReceipt.ocr).join(LedgerReceipt, LedgerReceipt.id == LedgerEntry.receipt_id)
        .where(LedgerEntry.status != "void")
    ).all()
    accounts = {(ocr or {}).get("payer_account" if d == "out" else "payee_account") for d, ocr in rows} - {None}
    return receipt_ai.transfer_direction(fields.payer, fields.payee, fields.payer_account, fields.payee_account, names, accounts)


def _own_bank(session: Session, direction: str, on_receipt: str | None, account: str | None) -> tuple[str | None, str | None]:
    """The company's bank for a scanned transfer, in this order:
    1. named on the receipt in text;
    2. the bank saved on an earlier entry whose receipt showed the same account (last digits);
    3. the bank on the company's latest bank transfer in the same direction.
    Bank apps often show their own name only as a logo, so 2 and 3 learn it from the user."""
    if on_receipt:
        return on_receipt, "receipt"
    if account:
        # Our account is the sender on money out and the receiver on money in, in this scan and in earlier ones.
        bank = session.scalar(
            select(LedgerEntry.bank_name).join(LedgerReceipt, LedgerReceipt.id == LedgerEntry.receipt_id)
            .where(LedgerEntry.bank_name.is_not(None), LedgerEntry.status != "void",
                   or_(and_(LedgerEntry.direction == "out", LedgerReceipt.ocr["payer_account"].astext == account),
                       and_(LedgerEntry.direction == "in", LedgerReceipt.ocr["payee_account"].astext == account)))
            .order_by(LedgerEntry.created_at.desc()).limit(1)
        )
        if bank:
            return bank, "account"
    bank = session.scalar(
        select(LedgerEntry.bank_name)
        .where(LedgerEntry.bank_name.is_not(None), LedgerEntry.direction == direction, LedgerEntry.status != "void",
               LedgerEntry.method.in_(("bank_transfer", "mobile_wallet")))
        .order_by(LedgerEntry.created_at.desc()).limit(1)
    )
    return (bank, "recent") if bank else (None, None)


@router.post("/receipts/scan", response_model=ScanOut)
def scan_receipt(body: ScanIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> ScanOut:
    """Read a receipt photo and suggest the fields; the user checks them before saving (FR45.11 to FR45.14)."""
    try:
        jpeg, image = receipt_ai.decode_receipt(body.image)
    except receipt_ai.ReceiptError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from None
    currency, _ = _currency(session, user.company_id)
    try:
        fields = get_receipt_reader().read(image)
        found = {"total": fields.total, "date": fields.date.isoformat() if fields.date else None, "vendor": fields.vendor,
                 "currency": fields.currency, "kind": fields.kind, "confidence": fields.confidence, "text": fields.text,
                 "payer_account": fields.payer_account, "payee_account": fields.payee_account}
    except receipt_ai.OcrUnavailable as error:
        fields, found = None, {"error": str(error)}
    receipt = LedgerReceipt(id=uuid.uuid4(), company_id=user.company_id, image=jpeg, ocr=found, uploaded_by=user.id)
    session.add(receipt)
    session.flush()
    if fields is None:
        return ScanOut(receipt_id=receipt.id, total=None, date=None, vendor=None, currency=None, currency_matches=None,
                       kind="other_expense", confidence=0.0, text=["The receipt reader is not installed; enter the amounts by hand."],
                       seconds=0.0)
    today = company_today(session, user.company_id)
    direction, why = _transfer_direction(session, user, fields)
    kind = fields.kind
    if direction == "in":
        kind = "other_income"
    elif direction == "out" and kind == "other_income":
        kind = "other_expense"
    bank_out, source_out = _own_bank(session, "out", fields.payer_bank, fields.payer_account)
    bank_in, source_in = _own_bank(session, "in", fields.payee_bank, fields.payee_account)
    return ScanOut(
        receipt_id=receipt.id,
        total=Decimal(str(round(fields.total, 3))) if fields.total else None,
        date=fields.date if fields.date and fields.date <= today + timedelta(days=1) else None,
        vendor=fields.vendor, currency=fields.currency,
        currency_matches=(fields.currency == currency) if fields.currency else None,
        kind=kind, confidence=fields.confidence, text=fields.text, seconds=fields.seconds,
        direction=direction, direction_reason=why,
        payer=fields.payer, payee=fields.payee, method=fields.method, reference=fields.reference,
        payer_bank=fields.payer_bank, payee_bank=fields.payee_bank,
        bank_out=bank_out, bank_in=bank_in, bank_source_out=source_out, bank_source_in=source_in,
        bank_charges=Decimal(str(fields.bank_charges)) if fields.bank_charges is not None else None,
    )


@router.get("/receipts/{receipt_id}/image")
def receipt_image(receipt_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*EVERYONE))) -> Response:
    receipt = session.get(LedgerReceipt, receipt_id)
    if receipt is None or (user.role not in FIN and receipt.uploaded_by != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Receipt photo not found.")
    return Response(receipt.image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------- reports

@router.get("/summary", response_model=Summary)
def summary(date_from: date | None = None, date_to: date | None = None, session: Session = Depends(get_session),
            user: User = Depends(require_roles(*FIN))) -> Summary:
    """Totals for a date range (FR45.22)."""
    date_from, date_to = _date_range(session, user, date_from, date_to)
    rows = session.execute(
        select(LedgerEntry.kind, func.sum(LedgerEntry.amount), func.count())
        .where(LedgerEntry.status.in_(COUNTED), LedgerEntry.entry_date >= date_from, LedgerEntry.entry_date <= date_to)
        .group_by(LedgerEntry.kind)
    ).all()
    money_in = sum((t for k, t, _ in rows if KINDS[k] == "in"), ZERO)
    money_out = sum((t for k, t, _ in rows if KINDS[k] == "out"), ZERO)
    pending = session.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.status == "pending"))
    flags = session.scalar(select(func.count()).select_from(LedgerEntry)
                           .where(LedgerEntry.anomaly_status == "flagged", LedgerEntry.status.in_(LIVE)))
    return Summary(currency=_currency(session, user.company_id)[0], date_from=date_from, date_to=date_to,
                   money_in=money_in, money_out=money_out, net=money_in - money_out, by_kind=_by_kind(rows),
                   pending_claims=pending or 0, open_flags=flags or 0)


def _phone_digits(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if phone.strip().startswith("0") and not phone.strip().startswith("00"):
        digits = settings.default_country_code + digits[1:]
    return digits or None


@router.get("/balances", response_model=list[Balance])
def balances(only_due: bool = False, session: Session = Depends(get_session), user: User = Depends(require_roles(*FIN))) -> list[Balance]:
    """What each client has paid against the quote, with a reminder to copy or send (FR45.19, FR45.20)."""
    bookings = list(session.scalars(
        select(Booking).where(or_(Booking.quoted_amount > 0, Booking.loss_charge > 0), Booking.status != "cancelled")
        .order_by(Booking.event_date)
    ))
    received = _received(session, [b.id for b in bookings])
    clients = {c.id: c for c in session.scalars(select(Client).where(Client.id.in_({b.client_id for b in bookings})))} if bookings else {}
    company = session.get(Company, user.company_id)
    currency, _ = _currency(session, user.company_id)
    today = company_today(session, user.company_id)
    out = []
    for b in bookings:
        got = received.get(b.id, ZERO)
        quoted = b.quoted_amount or ZERO
        charge = b.loss_charge or ZERO  # broken or lost items billed from Inventory
        due = quoted + charge - got
        state = "paid" if due == 0 else "overpaid" if due < 0 else "unpaid" if got <= 0 else "part_paid"
        if only_due and due <= 0:
            continue
        client = clients.get(b.client_id)
        reminder = url = None
        if due > 0 and client:
            when = "was" if b.event_date < today else "is"
            extra = f" (including {currency} {charge:,.2f} for broken or lost items)" if charge > 0 else ""
            reminder = (f"Dear {client.name}, a balance of {currency} {due:,.2f}{extra} {when} due for your "
                        f"{b.event_type.replace('_', ' ')} on {b.event_date:%d %b %Y}. "
                        f"Thank you for choosing {company.name if company else 'us'}.")
            if digits := _phone_digits(client.phone):
                url = f"https://wa.me/{digits}?text={quote(reminder)}"
        out.append(Balance(
            booking_id=b.id, booking_label=_booking_label(b, client), client_name=client.name if client else "—",
            client_phone=client.phone if client else None, event_date=b.event_date, status=b.status,
            quoted=quoted, loss_charge=charge, loss_charge_note=b.loss_charge_note, received=got, due=max(due, ZERO), state=state,
            overdue=due > 0 and b.event_date < today, reminder=reminder, whatsapp_url=url,
        ))
    return out


@router.get("/bookings/{booking_id}/statement", response_model=Statement)
def statement(booking_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*FIN))) -> Statement:
    """Income, costs and profit of one event (FR45.21)."""
    booking = session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Booking not found.")
    entries = list(session.scalars(select(LedgerEntry).where(LedgerEntry.booking_id == booking.id)
                                   .order_by(LedgerEntry.entry_date, LedgerEntry.created_at)))
    totals: dict[str, list] = {}
    for e in entries:
        if e.status in COUNTED:
            t = totals.setdefault(e.kind, [e.kind, ZERO, 0])
            t[1] += e.amount
            t[2] += 1
    income = sum((t for k, t, _ in totals.values() if k == "client_payment" or k == "other_income"), ZERO)
    income -= totals.get("client_refund", [None, ZERO])[1]
    expenses = sum((t for k, t, _ in totals.values() if KINDS[k] == "out" and k != "client_refund"), ZERO)
    profit = income - expenses
    names = _Names(session, entries) if entries else None
    client = session.get(Client, booking.client_id)
    return Statement(
        booking_id=booking.id, booking_label=_booking_label(booking, client), currency=_currency(session, user.company_id)[0],
        guest_count=booking.guest_count, quoted=booking.quoted_amount, income=income, expenses=expenses, profit=profit,
        margin=float(profit / income) if income > 0 else None,
        cost_per_guest=(expenses / booking.guest_count).quantize(Decimal("0.01")) if booking.guest_count else None,
        by_kind=_by_kind([tuple(t) for t in totals.values()]),
        entries=[names.out(e) for e in entries] if names else [],
    )


@router.get("/wages-due", response_model=list[WageDue])
def wages_due(date_from: date, date_to: date, session: Session = Depends(get_session),
              user: User = Depends(require_roles(*FIN))) -> list[WageDue]:
    """Days present (from M3 attendance) times daily wage, minus wages already paid (FR45.23)."""
    date_from, date_to = _date_range(session, user, date_from, date_to, max_days=92)
    zone = company_zone(session, user.company_id)
    start = datetime.combine(date_from, time.min, tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
    days: dict[uuid.UUID, set[date]] = defaultdict(set)
    for staff_id, logged_at in session.execute(
        select(AttendanceLog.staff_id, AttendanceLog.logged_at)
        .where(AttendanceLog.kind == "in", AttendanceLog.logged_at >= start, AttendanceLog.logged_at < end)
    ):
        days[staff_id].add(logged_at.astimezone(zone).date())
    paid = dict(session.execute(
        select(LedgerEntry.staff_id, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.kind == "wage", LedgerEntry.status.in_(COUNTED), LedgerEntry.staff_id.is_not(None),
               LedgerEntry.entry_date >= date_from, LedgerEntry.entry_date <= date_to)
        .group_by(LedgerEntry.staff_id)
    ).all())
    out = []
    for m in session.scalars(select(StaffMember).order_by(StaffMember.full_name)):
        present = len(days.get(m.id, ()))
        earned = m.daily_wage * present
        got = paid.get(m.id, ZERO)
        if present == 0 and got == 0:
            continue
        out.append(WageDue(staff_id=m.id, full_name=m.full_name, designation=m.designation, days_present=present,
                           daily_wage=m.daily_wage, earned=earned, paid=got, due=max(earned - got, ZERO)))
    return out


@router.get("/export")
def export_csv(date_from: date, date_to: date, session: Session = Depends(get_session), user: User = Depends(require_roles(*FIN))) -> Response:
    """The ledger for a date range as CSV (FR45.24)."""
    date_from, date_to = _date_range(session, user, date_from, date_to)
    entries = list(session.scalars(select(LedgerEntry).where(LedgerEntry.entry_date >= date_from, LedgerEntry.entry_date <= date_to)
                                   .order_by(LedgerEntry.entry_date, LedgerEntry.created_at)))
    names = _Names(session, entries) if entries else None
    currency, _ = _currency(session, user.company_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Type", "In/Out", f"Amount ({currency})", "Method", "Reference", "Party", "Event", "Description",
                     "Status", "Recorded by", "Flag", "Flag reasons"])
    for e in entries:
        o = names.out(e)
        writer.writerow([e.entry_date.isoformat(), o.kind_label, e.direction, f"{e.amount:.3f}".rstrip("0").rstrip("."),
                         e.method, e.reference or "", o.party, o.booking_label or "", e.description or "", e.status,
                         o.submitted_by_name or "", e.anomaly_status, " ".join(o.anomaly_reasons)])
    filename = f"ledger-{date_from:%Y%m%d}-{date_to:%Y%m%d}.csv"
    return Response(buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/ai-metrics")
def ai_metrics(_: User = Depends(require_roles(*FIN))) -> dict:
    return {"anomaly": get_detector().metrics, "receipt": get_receipt_reader().metrics}

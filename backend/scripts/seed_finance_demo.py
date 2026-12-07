"""Load M5 demo data into the Royal Caterers demo company: three months of ledger entries,
quotes on its bookings, a week of attendance (for wages due), two unusual entries for the
anomaly detector to flag and one pending fuel claim.

Run after scripts.seed_demo:  python -m scripts.seed_finance_demo
(seed_demo runs it too). Skipped if the company already has ledger entries.
"""

import random
import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.core.platform_admin import owner_engine
from app.db.session import SessionLocal, set_current_company
from app.models import Company, User
from app.modules.attendance.models import AttendanceLog, StaffMember
from app.modules.bookings.models import Booking
from app.modules.finance import routes as finance
from app.modules.finance.models import KINDS, FinanceSettings, LedgerEntry, LedgerHistory

DEMO_DOMAIN = "royal-demo.pk"
SUPPLIERS = [("Al-Rehman Meat Shop", 140), ("Metro Cash & Carry", 60), ("Green Valley Vegetables", 25), ("Hassan Tent Service", 45)]


def _company_id() -> uuid.UUID | None:
    with owner_engine().connect() as conn:
        found = conn.execute(text("SELECT company_id FROM users WHERE email = :e"), {"e": f"owner@{DEMO_DOMAIN}"}).scalar()
    return found


def seed(company_id: uuid.UUID) -> bool:
    rng = random.Random(8)
    with SessionLocal() as session, session.begin():
        set_current_company(session, company_id)
        if session.scalar(select(LedgerEntry.id).limit(1)):
            return False
        company = session.get(Company, company_id)
        zone = ZoneInfo(company.timezone)
        today = datetime.now(timezone.utc).astimezone(zone).date()
        users = {u.role: u for u in session.scalars(select(User))}
        accounts, driver_user = users["accounts"], users["driver"]
        staff = {s.full_name: s for s in session.scalars(select(StaffMember))}
        driver = staff.get("Kashif Ali")
        if driver and driver.user_id is None:
            driver.user_id = driver_user.id  # lets the driver's claims name him as staff

        if session.scalar(select(FinanceSettings)) is None:
            session.add(FinanceSettings(id=uuid.uuid4(), company_id=company_id, currency="PKR"))
        bookings = list(session.scalars(select(Booking).order_by(Booking.event_date)))
        for b in bookings:
            if b.quoted_amount is None:
                b.quoted_amount = Decimal(b.guest_count * rng.choice([1800, 2200, 2500]))

        entries: list[LedgerEntry] = []

        def add(kind, days_ago, amount, **links):
            day = today - timedelta(days=days_ago)
            created = datetime.combine(day, time(rng.randint(9, 19), rng.randint(0, 59)), tzinfo=zone)
            e = LedgerEntry(id=uuid.uuid4(), company_id=company_id, entry_date=day, kind=kind, direction=KINDS[kind],
                            amount=Decimal(str(round(amount))), method=links.pop("method", "cash"), status=links.pop("status", "posted"),
                            submitted_by=links.pop("by", accounts).id, anomaly_reasons=[], anomaly_status="none",
                            created_at=created, updated_at=created, **links)
            entries.append(e)

        # Three months of normal history (one imaginary event every few days).
        for days_ago in range(90, 6, -4):
            guests = rng.randint(120, 600)
            for name, per_guest in rng.sample(SUPPLIERS, 2):
                add("supplier_bill", days_ago, guests * per_guest * rng.uniform(0.85, 1.15), party_name=name, reference=f"INV-{rng.randint(1000, 9999)}")
            if driver:
                add("fuel", days_ago, rng.uniform(4200, 6200), staff_id=driver.id, by=driver_user)
            for s in rng.sample(list(staff.values()), 3):
                add("wage", days_ago - 1, s.daily_wage, staff_id=s.id, description="Event wage")
            if rng.random() < 0.5:
                add("petty_cash", days_ago, rng.uniform(800, 3000), party_name="Office petty cash", description="Tea, ice and tape")

        # Client advances and balances against the demo bookings.
        for b in bookings:
            if b.status in ("confirmed", "in_progress", "completed"):
                advance = b.quoted_amount * Decimal("0.4")
                add("client_payment", max((today - b.event_date).days, 0) + 12, advance, booking_id=b.id, client_id=b.client_id, method="bank_transfer")
                if b.status == "completed":
                    add("client_payment", max((today - b.event_date).days - 1, 0), b.quoted_amount * Decimal("0.35"),
                        booking_id=b.id, client_id=b.client_id)
                    add("supplier_bill", (today - b.event_date).days + 1, b.guest_count * 150, booking_id=b.id, party_name="Al-Rehman Meat Shop")

        # Two entries the detector should flag, and a claim waiting for approval.
        if driver:
            add("fuel", 3, 27500, staff_id=driver.id, by=driver_user, description="Fuel for the Murree event")
            add("fuel", 0, 4800, staff_id=driver.id, by=driver_user, status="pending", description="Fuel for tonight's wedding")
        add("supplier_bill", 2, 61200, party_name="Metro Cash & Carry", reference="INV-5521")
        add("supplier_bill", 1, 61200, party_name="Metro Cash & Carry", reference="INV-5521")

        entries.sort(key=lambda e: e.created_at)
        for e in entries:
            session.add(e)
            session.flush()
            finance._score(session, e)
            session.add(LedgerHistory(id=uuid.uuid4(), company_id=company_id, entry_id=e.id, actor_id=e.submitted_by,
                                      action="claimed" if e.status == "pending" else "created", detail="Demo data"))

        # A week of attendance, so "Wages due" has something to show.
        for offset in range(1, 8):
            day = today - timedelta(days=offset)
            for s in staff.values():
                if rng.random() < 0.8:
                    at = datetime.combine(day, time(rng.randint(9, 11), rng.randint(0, 59)), tzinfo=zone)
                    session.add(AttendanceLog(id=uuid.uuid4(), company_id=company_id, staff_id=s.id, kind="in", logged_at=at,
                                              method="manual", note="Demo attendance", recorded_by=users["manager"].id))
    return True


def main() -> None:
    company_id = _company_id()
    if company_id is None:
        print("Run python -m scripts.seed_demo first.")
        return
    print("Seeded finance demo for Royal Caterers" if seed(company_id) else "Skipped finance demo (ledger already has entries)")


if __name__ == "__main__":
    main()

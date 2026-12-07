"""Load the M4 concierge demo: a knowledge base and a few chats for Royal Caterers.

Run after `python -m scripts.seed_demo`:   python -m scripts.seed_concierge
Docker:  docker compose exec backend python -m scripts.seed_concierge
Safe to run twice: a company that already has knowledge-base entries is skipped.
"""

import uuid

from sqlalchemy import func, select, text

from app.db.session import SessionLocal, set_current_company
from app.models import User
from app.modules.concierge import service
from app.modules.concierge.ai.demo_kb import DEMO_KB
from app.modules.concierge.models import KbEntry

OWNER_EMAIL = "owner@royal-demo.pk"

# Demo chats from the simulator: (phone, name, messages)
CHATS = [
    ("+923451230001", "Ayesha Siddiqui", ["Assalam o alaikum", "gold package ka rate kya hai?", "advance kitna dena hoga?"]),
    ("+923451230002", "Usman Tariq", ["Salam, meri behn ki shadi hai 24 January ko", "350 mehman honge, Pearl Banquet mein. biryani aur qorma chahiye"]),
    ("+923451230003", "Farah Naz", ["کیا آپ کے پاس سبزی والے کھانے ہیں؟", "مینیجر سے بات کرنی ہے"]),
]


def main() -> None:
    with SessionLocal() as session, session.begin():
        row = session.execute(text("SELECT id, company_id FROM auth_find_user(:e, NULL)"), {"e": OWNER_EMAIL}).first()
        if row is None:
            print("Run `python -m scripts.seed_demo` first.")
            return
        set_current_company(session, row.company_id)
        if session.scalar(select(func.count()).select_from(KbEntry)):
            print("Skipped Royal Caterers concierge (already seeded)")
            return
        owner = session.get(User, row.id)
        service.get_settings(session, row.company_id)
        for item in DEMO_KB:
            entry = KbEntry(id=uuid.uuid4(), company_id=row.company_id, created_by=owner.id,
                            kind=item["kind"], title=item["title"], body=item["body"], is_active=True)
            session.add(entry)
            session.flush()
            service.index_entry(session, entry)
        for phone, name, messages in CHATS:
            conv = service.get_conversation(session, row.company_id, "simulator", phone, name)
            for message in messages:
                service.handle_incoming(session, row.company_id, conv, message)
        print(f"Seeded the concierge for Royal Caterers: {len(DEMO_KB)} knowledge-base entries, {len(CHATS)} chats")


if __name__ == "__main__":
    main()

"""M6 demo data for Royal Caterers: a depot, the venues of its bookings, three vehicles,
today's planned trip and yesterday's finished trip (with its GPS path, for the replay).

    python -m scripts.seed_fleet_demo        (seed_demo runs it too)

Safe to run again: it skips a company that already has vehicles.
"""

import math
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.db.session import SessionLocal, set_current_company
from app.models import Company, User
from app.modules.bookings.models import Booking
from app.modules.fleet.models import Place, Position, Stop, Trip, Vehicle

OWNER_EMAIL = "owner@royal-demo.pk"

DEPOT = ("Royal Caterers kitchen, I-9", "Street 6, I-9/2 Industrial Area, Islamabad", 33.6573, 73.0601)
# Venue names match the demo bookings, so the planner's "Add this day's events" finds them.
VENUES = [
    ("Grand Marquee, DHA Phase 2", "GT Road, DHA Phase 2, Islamabad", 33.5291, 73.1561),
    ("Tech Valley office, Blue Area", "Jinnah Avenue, Blue Area, Islamabad", 33.7105, 73.0577),
    ("Emerald Banquet Hall, F-7", "Jinnah Super Market, F-7 Markaz, Islamabad", 33.7209, 73.0553),
    ("Siddiqui residence, E-11", "Street 14, E-11/3, Islamabad", 33.6993, 72.9861),
    ("Lakeview Lawn, Bani Gala", "Bani Gala Road, Islamabad", 33.7134, 73.1537),
    ("Pearl Hall, G-11", "G-11 Markaz, Islamabad", 33.6686, 72.9985),
]
SUPPLIER = ("Sabzi Mandi (vegetables)", "I-11/4, Islamabad", 33.6455, 73.0157)


def _company_and_driver(session):
    row = session.execute(text("SELECT company_id FROM auth_find_user(:e, NULL)"), {"e": OWNER_EMAIL}).first()
    if row is None:
        return None, None
    set_current_company(session, row.company_id)
    driver = session.scalar(select(User).where(User.role == "driver").order_by(User.created_at))
    return row.company_id, driver


def _path(a, b, n):
    """n points from a to b along a gently curved line, like a road."""
    pts = []
    for i in range(n + 1):
        t = i / n
        bend = 0.006 * math.sin(math.pi * t)
        pts.append((a[0] + (b[0] - a[0]) * t + bend, a[1] + (b[1] - a[1]) * t - bend))
    return pts


def main() -> None:
    with SessionLocal() as session, session.begin():
        company_id, driver = _company_and_driver(session)
        if company_id is None:
            print("Royal Caterers not found; run scripts.seed_demo first.")
            return
        if session.scalar(select(func.count()).select_from(Vehicle)):
            print("Skipped fleet demo (Royal Caterers already has vehicles)")
            return
        zone = ZoneInfo(session.get(Company, company_id).timezone)
        today = datetime.now(timezone.utc).astimezone(zone).date()

        def place(spec, kind):
            p = Place(id=uuid.uuid4(), company_id=company_id, name=spec[0], address=spec[1], lat=spec[2], lng=spec[3], kind=kind)
            session.add(p)
            return p

        depot = place(DEPOT, "depot")
        venues = {spec[0]: place(spec, "venue") for spec in VENUES}
        place(SUPPLIER, "supplier")
        vans = [
            Vehicle(id=uuid.uuid4(), company_id=company_id, name="Shehzore van", plate_number="LEA-4521", kind="van",
                    capacity_kg=1200, default_driver_id=driver.id if driver else None),
            Vehicle(id=uuid.uuid4(), company_id=company_id, name="Suzuki pickup", plate_number="RIK-883", kind="pickup", capacity_kg=700),
            Vehicle(id=uuid.uuid4(), company_id=company_id, name="Mazda truck", plate_number="ICT-2210", kind="truck", capacity_kg=3500),
        ]
        session.add_all(vans)
        session.flush()
        if driver is None:
            print("Seeded fleet places and vehicles (no driver account found, so no trips)")
            return

        bookings = {b.venue: b for b in session.scalars(select(Booking))}

        def local(day, hh, mm):
            return datetime.combine(day, time(hh, mm), tzinfo=zone)

        # Today: deliver to the corporate lunch, then set up tonight's wedding. The driver starts it.
        trip = Trip(id=uuid.uuid4(), company_id=company_id, vehicle_id=vans[0].id, driver_id=driver.id,
                    start_place_id=depot.id, trip_date=today, planned_start=local(today, 11, 0), planned_minutes=330,
                    planned_km=31.0, notes="Take the extra chafing dishes for the wedding.")
        session.add(trip)
        session.flush()
        for seq, (venue, arrive, w_start, w_end, minutes, purpose) in enumerate([
            ("Tech Valley office, Blue Area", (11, 25), (11, 0), (12, 15), 40, "deliver"),
            ("Grand Marquee, DHA Phase 2", (12, 55), (12, 30), (16, 0), 60, "setup"),
        ], start=1):
            b = bookings.get(venue)
            session.add(Stop(id=uuid.uuid4(), company_id=company_id, trip_id=trip.id, seq=seq, place_id=venues[venue].id,
                             booking_id=b.id if b else None, purpose=purpose, window_start=local(today, *w_start),
                             window_end=local(today, *w_end), service_minutes=minutes,
                             planned_arrival=local(today, *arrive), eta=local(today, *arrive)))

        # Yesterday: a finished trip to Pearl Hall and back, with its GPS path for the replay.
        yday = today - timedelta(days=1)
        done = Trip(id=uuid.uuid4(), company_id=company_id, vehicle_id=vans[0].id, driver_id=driver.id,
                    start_place_id=depot.id, trip_date=yday, planned_start=local(yday, 16, 0), status="completed",
                    started_at=local(yday, 16, 4), ended_at=local(yday, 17, 20), planned_minutes=70, planned_km=7.2)
        session.add(done)
        session.flush()
        pearl = venues["Pearl Hall, G-11"]
        session.add(Stop(id=uuid.uuid4(), company_id=company_id, trip_id=done.id, seq=1, place_id=pearl.id,
                         booking_id=bookings["Pearl Hall, G-11"].id if "Pearl Hall, G-11" in bookings else None,
                         purpose="collect", window_start=local(yday, 16, 15), window_end=local(yday, 17, 0),
                         service_minutes=40, planned_arrival=local(yday, 16, 22), arrived_at=local(yday, 16, 27),
                         departed_at=local(yday, 17, 5), status="done"))
        clock = local(yday, 16, 4)
        for lat, lng in _path((depot.lat, depot.lng), (pearl.lat, pearl.lng), 20):
            session.add(Position(id=uuid.uuid4(), company_id=company_id, vehicle_id=vans[0].id, trip_id=done.id,
                                 driver_id=driver.id, lat=lat, lng=lng, accuracy_m=8, speed_kmh=32, source="phone",
                                 recorded_at=clock))
            clock += timedelta(minutes=1, seconds=10)
        # The truck has a GPS tracker parked at the depot.
        session.add(Position(id=uuid.uuid4(), company_id=company_id, vehicle_id=vans[2].id, lat=depot.lat + 0.0004,
                             lng=depot.lng - 0.0003, accuracy_m=5, speed_kmh=0, source="tracker",
                             recorded_at=datetime.now(timezone.utc) - timedelta(minutes=2)))
    print("Seeded fleet demo: depot, 7 places, 3 vehicles, today's trip for the driver and yesterday's replay")


if __name__ == "__main__":
    main()

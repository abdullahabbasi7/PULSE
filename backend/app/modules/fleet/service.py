"""M6 business logic shared by the REST routes, the WebSockets and the GPS tracker endpoint."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ai_cache import get_model
from app.core.clock import company_zone
from app.core.config import settings
from app.models import User
from app.modules.bookings.models import Booking, Client
from app.modules.fleet.ai.eta import MODEL_FILE, EtaModel, train_and_save
from app.modules.fleet.ai.geo import haversine_km
from app.modules.fleet.models import Place, Position, Stop, Trip, Vehicle
from app.modules.fleet.schemas import Alert, PlaceOut, PositionIn, PositionOut, StopIn, StopOut, TripIn, TripOut

ARRIVAL_RADIUS_M = 150  # FR46.7: a fix this close to the next stop counts as arriving
LATE_GRACE = timedelta(minutes=10)  # FR46.15
LOST_SIGNAL = timedelta(minutes=5)
LATE_DEPARTURE = timedelta(minutes=15)
MAX_FUTURE = timedelta(minutes=5)  # FR46.11
MAX_ACCURACY_M = 500


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_eta_model() -> EtaModel:
    path = Path(settings.ai_model_dir) / MODEL_FILE
    return get_model("fleet_eta", lambda: EtaModel.load(path), lambda: train_and_save(path))


def local_dt(day: date, at: time, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, at, tzinfo=zone)


# ---------------------------------------------------------------- lookups

def get_or_404(session: Session, model, obj_id: uuid.UUID, what: str, for_update: bool = False):
    obj = session.get(model, obj_id, with_for_update=for_update)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found.")
    return obj


def check_driver(session: Session, driver_id: uuid.UUID) -> User:
    driver = session.get(User, driver_id)
    if driver is None or not driver.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    if driver.role != "driver":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{driver.full_name} does not have the driver role.")
    return driver


def place_out(p: Place) -> PlaceOut:
    return PlaceOut(id=p.id, name=p.name, kind=p.kind, address=p.address, lat=p.lat, lng=p.lng, is_active=p.is_active)


def position_out(p: Position) -> PositionOut:
    return PositionOut(lat=p.lat, lng=p.lng, accuracy_m=p.accuracy_m, speed_kmh=p.speed_kmh, heading=p.heading,
                       source=p.source, recorded_at=p.recorded_at)


# ---------------------------------------------------------------- scheduling

@dataclass
class Leg:
    arrival: datetime
    km: float
    minutes: float


def schedule(start: datetime, origin: tuple[float, float], stops: list[tuple[tuple[float, float], datetime | None, int]]) -> list[Leg]:
    """Planned arrival at each stop: drive (ETA model at the time of leaving), wait for the window, serve.

    `stops` holds (point, window_start, service_minutes) for each stop in order.
    """
    eta = get_eta_model()
    legs, here, clock = [], origin, start
    for point, window_start, service in stops:
        km = haversine_km(*here, *point)
        minutes = eta.minutes(km, clock)
        arrival = clock + timedelta(minutes=minutes)
        legs.append(Leg(arrival, km, minutes))
        begin = max(arrival, window_start) if window_start else arrival
        clock, here = begin + timedelta(minutes=service), point
    return legs


def create_trip(session: Session, user: User, body: TripIn, from_plan: bool = False) -> Trip:
    """FR46.3 / FR46.4: save a trip and its stops with planned arrival times."""
    zone = company_zone(session, user.company_id)
    vehicle = get_or_404(session, Vehicle, body.vehicle_id, "Vehicle")
    if not vehicle.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{vehicle.name} is deactivated and cannot go on a trip.")
    check_driver(session, body.driver_id)
    start_place = get_or_404(session, Place, body.start_place_id, "Start place")
    places = {}
    for s in body.stops:
        if s.place_id not in places:
            places[s.place_id] = get_or_404(session, Place, s.place_id, "Stop place")
        if s.booking_id is not None:
            get_or_404(session, Booking, s.booking_id, "Booking")

    planned_start = local_dt(body.trip_date, body.start_time, zone)
    windows = [
        (local_dt(body.trip_date, s.window_start, zone) if s.window_start else None,
         local_dt(body.trip_date, s.window_end, zone) if s.window_end else None)
        for s in body.stops
    ]
    legs = schedule(
        planned_start, (start_place.lat, start_place.lng),
        [((places[s.place_id].lat, places[s.place_id].lng), w[0], s.service_minutes) for s, w in zip(body.stops, windows)],
    )
    last = body.stops[-1]
    end = max(legs[-1].arrival, windows[-1][0] or legs[-1].arrival) + timedelta(minutes=last.service_minutes)

    trip = Trip(
        id=uuid.uuid4(), company_id=user.company_id, vehicle_id=vehicle.id, driver_id=body.driver_id,
        start_place_id=start_place.id, trip_date=body.trip_date, planned_start=planned_start, status="planned",
        planned_minutes=round((end - planned_start).total_seconds() / 60), planned_km=round(sum(l.km for l in legs), 2),
        from_plan=from_plan, notes=body.notes, created_by=user.id,
    )
    session.add(trip)
    session.flush()
    for seq, (s, (w_start, w_end), leg) in enumerate(zip(body.stops, windows, legs), start=1):
        session.add(Stop(
            id=uuid.uuid4(), company_id=user.company_id, trip_id=trip.id, seq=seq, place_id=s.place_id,
            booking_id=s.booking_id, purpose=s.purpose, load_kg=s.load_kg, window_start=w_start, window_end=w_end,
            service_minutes=s.service_minutes, planned_arrival=leg.arrival, eta=leg.arrival, note=s.note,
        ))
    session.flush()
    return trip


def trip_stops(session: Session, trip_id: uuid.UUID) -> list[Stop]:
    return list(session.scalars(select(Stop).where(Stop.trip_id == trip_id).order_by(Stop.seq)))


def next_stop(stops: list[Stop]) -> Stop | None:
    return next((s for s in stops if s.status in ("pending", "arrived")), None)


def _late(stop: Stop) -> bool:
    if stop.window_end is None or stop.status in ("done", "skipped"):
        return False
    when = stop.arrived_at or stop.eta or stop.planned_arrival
    return when is not None and when > stop.window_end + (LATE_GRACE if stop.eta and stop.status == "pending" else timedelta())


def _booking_labels(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = session.execute(
        select(Booking.id, Booking.event_type, Client.name).join(Client, Client.id == Booking.client_id).where(Booking.id.in_(ids))
    )
    return {bid: f"{name}: {etype.replace('_', ' ')}" for bid, etype, name in rows}


def trip_out(session: Session, trip: Trip, stops: list[Stop] | None = None) -> TripOut:
    stops = stops if stops is not None else trip_stops(session, trip.id)
    vehicle = session.get(Vehicle, trip.vehicle_id)
    driver = session.get(User, trip.driver_id)
    start = session.get(Place, trip.start_place_id)
    places = {p.id: p for p in session.scalars(select(Place).where(Place.id.in_({s.place_id for s in stops})))}
    labels = _booking_labels(session, {s.booking_id for s in stops if s.booking_id})
    out_stops = [
        StopOut(
            id=s.id, seq=s.seq, place_id=s.place_id, place_name=places[s.place_id].name, address=places[s.place_id].address,
            lat=places[s.place_id].lat, lng=places[s.place_id].lng, booking_id=s.booking_id,
            booking_label=labels.get(s.booking_id) if s.booking_id else None, purpose=s.purpose, load_kg=s.load_kg,
            window_start=s.window_start, window_end=s.window_end, service_minutes=s.service_minutes,
            planned_arrival=s.planned_arrival, eta=s.eta if trip.status == "in_progress" else s.planned_arrival,
            arrived_at=s.arrived_at, departed_at=s.departed_at, status=s.status, note=s.note, late=_late(s),
        )
        for s in stops
    ]
    zone = company_zone(session, trip.company_id)
    warnings = [
        f"Stop {s.seq} ({s.place_name}) is planned for {s.planned_arrival.astimezone(zone):%H:%M}, "
        f"after its window closes."
        for s in out_stops
        if trip.status == "planned" and s.window_end and s.planned_arrival and s.planned_arrival > s.window_end
    ]
    nxt = next_stop(stops) if trip.status in ("planned", "in_progress") else None
    nxt_place = places.get(nxt.place_id) if nxt else None
    return TripOut(
        id=trip.id, vehicle_id=trip.vehicle_id, vehicle_name=vehicle.name, plate_number=vehicle.plate_number,
        driver_id=trip.driver_id, driver_name=driver.full_name if driver else "Unknown", start_place=place_out(start),
        trip_date=trip.trip_date, planned_start=trip.planned_start, status=trip.status, started_at=trip.started_at,
        ended_at=trip.ended_at, cancel_reason=trip.cancel_reason, planned_minutes=trip.planned_minutes,
        planned_km=trip.planned_km, from_plan=trip.from_plan, notes=trip.notes, stops=out_stops, warnings=warnings,
        next_stop_id=nxt.id if nxt else None,
        directions_url=(f"https://www.google.com/maps/dir/?api=1&destination={nxt_place.lat},{nxt_place.lng}"
                        f"&travelmode=driving" if nxt_place else None),
    )


# ---------------------------------------------------------------- trip actions

def in_progress_trip_for(session: Session, *, vehicle_id: uuid.UUID | None = None, driver_id: uuid.UUID | None = None) -> Trip | None:
    stmt = select(Trip).where(Trip.status == "in_progress")
    if vehicle_id:
        stmt = stmt.where(Trip.vehicle_id == vehicle_id)
    if driver_id:
        stmt = stmt.where(Trip.driver_id == driver_id)
    return session.scalars(stmt.order_by(Trip.started_at.desc())).first()


def start_trip(session: Session, trip: Trip, actor: User) -> None:
    if trip.status != "planned":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This trip is already {trip.status.replace('_', ' ')}.")
    busy = in_progress_trip_for(session, vehicle_id=trip.vehicle_id) or in_progress_trip_for(session, driver_id=trip.driver_id)
    if busy is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This vehicle or driver is already on another trip. Finish that trip first.")
    trip.status, trip.started_at = "in_progress", utcnow()
    _dispatch_bookings(session, trip, actor)
    refresh_etas(session, trip, None)


def _dispatch_bookings(session: Session, trip: Trip, actor: User) -> None:
    """Show linked events as dispatched on the M1 live board (FR27/FR28)."""
    from app.modules.bookings.routes import _log  # local import: bookings is a separate module

    for stop in trip_stops(session, trip.id):
        if stop.booking_id is None:
            continue
        booking = session.get(Booking, stop.booking_id, with_for_update=True)
        if booking and booking.status in ("confirmed", "in_progress") and booking.progress == "scheduled":
            booking.progress = "dispatched"
            booking.status = "in_progress"
            _log(session, booking, actor, "progress", "scheduled → dispatched (vehicle left on a trip)")


def mark_arrived(stop: Stop, when: datetime | None = None) -> None:
    if stop.status == "pending":
        stop.status, stop.arrived_at = "arrived", when or utcnow()


def finish_stop(session: Session, trip: Trip, stop: Stop, done: bool, reason: str | None = None) -> None:
    if trip.status != "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the trip first.")
    if stop.status in ("done", "skipped"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This stop is already finished.")
    now = utcnow()
    if done:
        mark_arrived(stop, now)
        stop.status, stop.departed_at = "done", now
    else:
        stop.status, stop.note = "skipped", f"Skipped: {reason}"
    stops = trip_stops(session, trip.id)
    if all(s.status in ("done", "skipped") for s in stops):
        trip.status, trip.ended_at = "completed", now
    else:
        refresh_etas(session, trip, latest_position(session, trip.vehicle_id, trip))


# ---------------------------------------------------------------- positions and ETAs

def latest_position(session: Session, vehicle_id: uuid.UUID, trip: Trip | None = None) -> Position | None:
    stmt = select(Position).where(Position.vehicle_id == vehicle_id)
    if trip is not None and trip.started_at is not None:
        stmt = stmt.where(Position.recorded_at >= trip.started_at - timedelta(minutes=10))
    return session.scalars(stmt.order_by(Position.recorded_at.desc()).limit(1)).first()


def refresh_etas(session: Session, trip: Trip, position: Position | None) -> None:
    """FR46.14: re-estimate arrival at every remaining stop from where the vehicle is now."""
    stops = trip_stops(session, trip.id)
    remaining = [s for s in stops if s.status in ("pending", "arrived")]
    if not remaining:
        return
    now = utcnow()
    places = {p.id: p for p in session.scalars(select(Place).where(Place.id.in_({s.place_id for s in remaining})))}
    if position is not None:
        here = (position.lat, position.lng)
    else:
        done = [s for s in stops if s.status == "done"]
        last_place = session.get(Place, done[-1].place_id if done else trip.start_place_id)
        here = (last_place.lat, last_place.lng)
    eta_model = get_eta_model()
    zone = company_zone(session, trip.company_id)
    clock = max(now, trip.started_at or now)
    for s in remaining:
        place = places[s.place_id]
        if s.status == "arrived":
            s.eta = s.arrived_at
            begin = max(s.arrived_at, s.window_start) if s.window_start else s.arrived_at
            clock = max(clock, begin + timedelta(minutes=s.service_minutes))
        else:
            km = haversine_km(*here, place.lat, place.lng)
            s.eta = clock + timedelta(minutes=eta_model.minutes(km, clock.astimezone(zone)))
            begin = max(s.eta, s.window_start) if s.window_start else s.eta
            clock = begin + timedelta(minutes=s.service_minutes)
        here = (place.lat, place.lng)
    session.flush()


def validate_fix(fix: PositionIn) -> datetime:
    """FR46.11: refuse impossible or unusable positions. Returns the fix time."""
    now = utcnow()
    when = fix.recorded_at or now
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > now + MAX_FUTURE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This position is dated in the future. Check the phone's clock.")
    if fix.accuracy_m is not None and fix.accuracy_m > MAX_ACCURACY_M:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"This position is only accurate to {fix.accuracy_m:.0f} m, so it was not used.")
    if abs(fix.lat) < 1e-6 and abs(fix.lng) < 1e-6:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The GPS has no fix yet (0, 0).")
    return when


def record_position(
    session: Session, company_id: uuid.UUID, vehicle: Vehicle, trip: Trip | None, driver_id: uuid.UUID | None,
    fix: PositionIn, source: str,
) -> dict:
    """Store a GPS fix, apply the arrival geofence, refresh ETAs. Returns the live update to broadcast."""
    when = validate_fix(fix)
    pos = Position(
        id=uuid.uuid4(), company_id=company_id, vehicle_id=vehicle.id, trip_id=trip.id if trip else None,
        driver_id=driver_id, lat=fix.lat, lng=fix.lng, accuracy_m=fix.accuracy_m, speed_kmh=fix.speed_kmh,
        heading=fix.heading, source=source, recorded_at=when,
    )
    session.add(pos)
    session.flush()
    arrived = None
    if trip is not None and trip.status == "in_progress":
        stops = trip_stops(session, trip.id)
        nxt = next_stop(stops)
        if nxt is not None and nxt.status == "pending":
            place = session.get(Place, nxt.place_id)
            if haversine_km(fix.lat, fix.lng, place.lat, place.lng) * 1000 <= ARRIVAL_RADIUS_M:
                mark_arrived(nxt, when)
                arrived = nxt.id
        refresh_etas(session, trip, pos)
    return live_update(session, vehicle, trip, pos, arrived)


def live_update(session: Session, vehicle: Vehicle, trip: Trip | None, pos: Position, arrived: uuid.UUID | None = None) -> dict:
    """The message pushed to open live maps for one vehicle."""
    trip_view = trip_out(session, trip) if trip is not None else None
    nxt = next((s for s in trip_view.stops if s.id == trip_view.next_stop_id), None) if trip_view else None
    alerts = trip_alerts(session, trip, trip_view) if trip is not None else []
    return {
        "type": "position",
        "vehicle_id": str(vehicle.id),
        "position": position_out(pos).model_dump(mode="json"),
        "trip_id": str(trip.id) if trip else None,
        "next_stop": nxt.model_dump(mode="json") if nxt else None,
        "arrived_stop_id": str(arrived) if arrived else None,
        "alerts": [a.model_dump(mode="json") for a in alerts],
    }


# ---------------------------------------------------------------- alerts

def trip_alerts(session: Session, trip: Trip, view: TripOut | None = None, now: datetime | None = None) -> list[Alert]:
    """FR46.15: late arrival, lost signal and late departure."""
    now = now or utcnow()
    view = view or trip_out(session, trip)
    base = {"trip_id": trip.id, "vehicle_name": view.vehicle_name, "driver_name": view.driver_name}
    zone = company_zone(session, trip.company_id)
    alerts: list[Alert] = []
    if trip.status == "planned" and now > trip.planned_start + LATE_DEPARTURE and now - trip.planned_start < timedelta(hours=12):
        late_by = int((now - trip.planned_start).total_seconds() // 60)
        alerts.append(Alert(kind="late_departure", message=f"{view.vehicle_name} was due to leave at "
                            f"{trip.planned_start.astimezone(zone):%H:%M} and has not started ({late_by} min late).", **base))
    if trip.status != "in_progress":
        return alerts
    last = latest_position(session, trip.vehicle_id, trip)
    since = last.recorded_at if last else trip.started_at
    if since and now - since > LOST_SIGNAL:
        mins = int((now - since).total_seconds() // 60)
        alerts.append(Alert(kind="lost_signal", message=f"No location from {view.vehicle_name} for {mins} min.", **base))
    for s in view.stops:
        if s.status == "pending" and s.window_end and s.eta and s.eta > s.window_end + LATE_GRACE:
            late = int((s.eta - s.window_end).total_seconds() // 60)
            alerts.append(Alert(
                kind="late_arrival", stop_id=s.id,
                message=f"{view.vehicle_name} is expected at {s.place_name} at {s.eta.astimezone(zone):%H:%M}, "
                        f"{late} min after the window closes ({s.window_end.astimezone(zone):%H:%M}).",
                **base,
            ))
            break  # one late alert per trip: the first late stop pushes the rest back anyway
    return alerts


def open_trips_today(session: Session, today: date) -> list[Trip]:
    return list(session.scalars(
        select(Trip).where(
            (Trip.status == "in_progress") | ((Trip.status == "planned") & (Trip.trip_date >= today - timedelta(days=1)) & (Trip.trip_date <= today))
        ).order_by(Trip.planned_start)
    ))


"""M6 Fleet Telemetry & Route Optimisation API (FR46.1-FR46.17)."""

from __future__ import annotations

import secrets
import time as clock
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, Response
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_roles
from app.core.clock import company_today, company_zone
from app.db.session import SessionLocal, set_current_company
from app.models import User
from app.modules.bookings.models import Booking, Client
from app.modules.fleet import service
from app.modules.fleet.ai.geo import haversine_km, path_km
from app.modules.fleet.ai.planner import PlanStop, PlanVehicle, first_come_baseline, solve, why_unassigned
from app.modules.fleet.live import authenticate, company_session, hub
from app.modules.fleet.models import Place, Position, Stop, Trip, Vehicle
from app.modules.fleet.schemas import (
    Alert,
    BookingStopHint,
    DriverOut,
    LiveSnapshot,
    LiveVehicle,
    PlaceIn,
    PlaceOut,
    PlaceUpdate,
    PlannedRoute,
    PlannedStop,
    PlanIn,
    PlanOut,
    PlanSummary,
    PositionIn,
    ReasonIn,
    ReplayOut,
    TrackerKeyOut,
    TripIn,
    TripOut,
    VehicleIn,
    VehicleOut,
    VehicleUpdate,
)

router = APIRouter(prefix="/fleet", tags=["M6 fleet"])

MANAGE = ("owner", "manager")
TRIP_ACTORS = ("owner", "manager", "driver")
PLAN_TIME_LIMIT_S = 3.0


def get_eta_model():
    return service.get_eta_model()


# ---------------------------------------------------------------- vehicles (FR46.1)

def _vehicle_out(session: Session, v: Vehicle) -> VehicleOut:
    driver = session.get(User, v.default_driver_id) if v.default_driver_id else None
    return VehicleOut(
        id=v.id, name=v.name, plate_number=v.plate_number, kind=v.kind, capacity_kg=v.capacity_kg,
        default_driver_id=v.default_driver_id, default_driver_name=driver.full_name if driver else None,
        has_tracker=v.tracker_key is not None, notes=v.notes, is_active=v.is_active,
    )


def _plate_taken(session: Session, plate: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(Vehicle.id).where(func.upper(Vehicle.plate_number) == plate.upper())
    if exclude:
        stmt = stmt.where(Vehicle.id != exclude)
    return session.scalar(stmt) is not None


@router.get("/vehicles", response_model=list[VehicleOut])
def list_vehicles(include_inactive: bool = False, session: Session = Depends(get_session),
                  _: User = Depends(require_roles(*MANAGE))) -> list[VehicleOut]:
    stmt = select(Vehicle).order_by(Vehicle.name)
    if not include_inactive:
        stmt = stmt.where(Vehicle.is_active.is_(True))
    return [_vehicle_out(session, v) for v in session.scalars(stmt)]


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create_vehicle(body: VehicleIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> VehicleOut:
    if _plate_taken(session, body.plate_number):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A vehicle with plate number {body.plate_number} is already registered.")
    if body.default_driver_id:
        service.check_driver(session, body.default_driver_id)
    vehicle = Vehicle(id=uuid.uuid4(), company_id=user.company_id, **body.model_dump())
    session.add(vehicle)
    session.flush()
    return _vehicle_out(session, vehicle)


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
def update_vehicle(vehicle_id: uuid.UUID, body: VehicleUpdate, session: Session = Depends(get_session),
                   _: User = Depends(require_roles(*MANAGE))) -> VehicleOut:
    vehicle = service.get_or_404(session, Vehicle, vehicle_id, "Vehicle", for_update=True)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("plate_number") and _plate_taken(session, changes["plate_number"], exclude=vehicle.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A vehicle with plate number {changes['plate_number']} is already registered.")
    if changes.get("default_driver_id"):
        service.check_driver(session, changes["default_driver_id"])
    if changes.get("is_active") is False and service.in_progress_trip_for(session, vehicle_id=vehicle.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{vehicle.name} is on a trip right now. Deactivate it after the trip.")
    for field, value in changes.items():
        setattr(vehicle, field, value)
    session.flush()
    return _vehicle_out(session, vehicle)


@router.post("/vehicles/{vehicle_id}/tracker-key", response_model=TrackerKeyOut)
def new_tracker_key(vehicle_id: uuid.UUID, session: Session = Depends(get_session),
                    _: User = Depends(require_roles(*MANAGE))) -> TrackerKeyOut:
    """FR46.10: (re)generate the secret key a GPS tracker uses. The old key stops working."""
    vehicle = service.get_or_404(session, Vehicle, vehicle_id, "Vehicle", for_update=True)
    vehicle.tracker_key = "trk_" + secrets.token_urlsafe(18)
    session.flush()
    return TrackerKeyOut(vehicle_id=vehicle.id, tracker_key=vehicle.tracker_key,
                         url_path=f"/api/v1/fleet/tracker?id={vehicle.tracker_key}")


@router.delete("/vehicles/{vehicle_id}/tracker-key", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def remove_tracker_key(vehicle_id: uuid.UUID, session: Session = Depends(get_session),
                       _: User = Depends(require_roles(*MANAGE))) -> Response:
    vehicle = service.get_or_404(session, Vehicle, vehicle_id, "Vehicle", for_update=True)
    vehicle.tracker_key = None
    session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/drivers", response_model=list[DriverOut])
def list_drivers(session: Session = Depends(get_session), _: User = Depends(require_roles(*MANAGE))) -> list[DriverOut]:
    users = session.scalars(select(User).where(User.role == "driver", User.is_active.is_(True)).order_by(User.full_name))
    return [DriverOut(id=u.id, full_name=u.full_name, phone=u.phone) for u in users]


# ---------------------------------------------------------------- places (FR46.2)

@router.get("/places", response_model=list[PlaceOut])
def list_places(include_inactive: bool = False, session: Session = Depends(get_session),
                _: User = Depends(require_roles(*MANAGE))) -> list[PlaceOut]:
    stmt = select(Place).order_by(Place.kind != "depot", Place.name)
    if not include_inactive:
        stmt = stmt.where(Place.is_active.is_(True))
    return [service.place_out(p) for p in session.scalars(stmt)]


@router.post("/places", response_model=PlaceOut, status_code=status.HTTP_201_CREATED)
def create_place(body: PlaceIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> PlaceOut:
    place = Place(id=uuid.uuid4(), company_id=user.company_id, **body.model_dump())
    session.add(place)
    session.flush()
    return service.place_out(place)


@router.patch("/places/{place_id}", response_model=PlaceOut)
def update_place(place_id: uuid.UUID, body: PlaceUpdate, session: Session = Depends(get_session),
                 _: User = Depends(require_roles(*MANAGE))) -> PlaceOut:
    changes = body.model_dump(exclude_unset=True)
    place = service.get_or_404(session, Place, place_id, "Place", for_update=True)
    for field, value in changes.items():
        setattr(place, field, value)
    session.flush()
    return service.place_out(place)


# ---------------------------------------------------------------- trips (FR46.3-FR46.8)

def _trip_for_actor(session: Session, trip_id: uuid.UUID, user: User, for_update: bool = False) -> Trip:
    trip = service.get_or_404(session, Trip, trip_id, "Trip", for_update=for_update)
    if user.role == "driver" and trip.driver_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found.")  # drivers see only their own trips
    return trip


@router.get("/trips", response_model=list[TripOut])
def list_trips(
    day: date | None = None,
    status_: str | None = Query(default=None, alias="status"),
    session: Session = Depends(get_session),
    user: User = Depends(require_roles(*MANAGE)),
) -> list[TripOut]:
    stmt = select(Trip).order_by(Trip.planned_start)
    stmt = stmt.where(Trip.trip_date == (day or company_today(session, user.company_id)))
    if status_:
        stmt = stmt.where(Trip.status == status_)
    return [service.trip_out(session, t) for t in session.scalars(stmt)]


@router.post("/trips", response_model=TripOut, status_code=status.HTTP_201_CREATED)
def create_trip(body: TripIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> TripOut:
    return service.trip_out(session, service.create_trip(session, user, body))


@router.get("/my/trips", response_model=list[TripOut])
def my_trips(session: Session = Depends(get_session), user: User = Depends(require_roles(*TRIP_ACTORS))) -> list[TripOut]:
    """FR46.5: the driver's trips in progress, and those planned from yesterday onwards."""
    today = company_today(session, user.company_id)
    stmt = (
        select(Trip)
        .where(Trip.driver_id == user.id)
        .where((Trip.status == "in_progress") | ((Trip.status == "planned") & (Trip.trip_date >= today - timedelta(days=1))))
        .order_by(Trip.status != "in_progress", Trip.planned_start)
        .limit(20)
    )
    return [service.trip_out(session, t) for t in session.scalars(stmt)]


@router.get("/trips/{trip_id}", response_model=TripOut)
def get_trip(trip_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*TRIP_ACTORS))) -> TripOut:
    return service.trip_out(session, _trip_for_actor(session, trip_id, user))


@router.post("/trips/{trip_id}/start", response_model=TripOut)
def start_trip(trip_id: uuid.UUID, session: Session = Depends(get_session), user: User = Depends(require_roles(*TRIP_ACTORS))) -> TripOut:
    trip = _trip_for_actor(session, trip_id, user, for_update=True)
    service.start_trip(session, trip, user)
    out = service.trip_out(session, trip)
    hub.publish(user.company_id, {"type": "trip", "trip_id": str(trip.id), "status": trip.status})
    return out


def _stop(session: Session, trip: Trip, stop_id: uuid.UUID) -> Stop:
    stop = session.get(Stop, stop_id, with_for_update=True)
    if stop is None or stop.trip_id != trip.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stop not found.")
    return stop


@router.post("/trips/{trip_id}/stops/{stop_id}/arrive", response_model=TripOut)
def arrive(trip_id: uuid.UUID, stop_id: uuid.UUID, session: Session = Depends(get_session),
           user: User = Depends(require_roles(*TRIP_ACTORS))) -> TripOut:
    trip = _trip_for_actor(session, trip_id, user, for_update=True)
    if trip.status != "in_progress":
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the trip first.")
    stop = _stop(session, trip, stop_id)
    if stop.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Arrival at this stop is already recorded.")
    service.mark_arrived(stop)
    session.flush()
    out = service.trip_out(session, trip)
    hub.publish(user.company_id, {"type": "trip", "trip_id": str(trip.id), "status": trip.status})
    return out


@router.post("/trips/{trip_id}/stops/{stop_id}/done", response_model=TripOut)
def stop_done(trip_id: uuid.UUID, stop_id: uuid.UUID, session: Session = Depends(get_session),
              user: User = Depends(require_roles(*TRIP_ACTORS))) -> TripOut:
    trip = _trip_for_actor(session, trip_id, user, for_update=True)
    service.finish_stop(session, trip, _stop(session, trip, stop_id), done=True)
    session.flush()
    hub.publish(user.company_id, {"type": "trip", "trip_id": str(trip.id), "status": trip.status})
    return service.trip_out(session, trip)


@router.post("/trips/{trip_id}/stops/{stop_id}/skip", response_model=TripOut)
def stop_skip(trip_id: uuid.UUID, stop_id: uuid.UUID, body: ReasonIn, session: Session = Depends(get_session),
              user: User = Depends(require_roles(*TRIP_ACTORS))) -> TripOut:
    trip = _trip_for_actor(session, trip_id, user, for_update=True)
    service.finish_stop(session, trip, _stop(session, trip, stop_id), done=False, reason=body.reason.strip())
    session.flush()
    hub.publish(user.company_id, {"type": "trip", "trip_id": str(trip.id), "status": trip.status})
    return service.trip_out(session, trip)


@router.post("/trips/{trip_id}/cancel", response_model=TripOut)
def cancel_trip(trip_id: uuid.UUID, body: ReasonIn, session: Session = Depends(get_session),
                user: User = Depends(require_roles(*MANAGE))) -> TripOut:
    trip = service.get_or_404(session, Trip, trip_id, "Trip", for_update=True)
    if trip.status in ("completed", "cancelled"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"This trip is already {trip.status}.")
    trip.status, trip.cancel_reason, trip.ended_at = "cancelled", body.reason.strip(), service.utcnow()
    session.flush()
    hub.publish(user.company_id, {"type": "trip", "trip_id": str(trip.id), "status": trip.status})
    return service.trip_out(session, trip)


@router.get("/trips/{trip_id}/replay", response_model=ReplayOut)
def replay(trip_id: uuid.UUID, session: Session = Depends(get_session), _: User = Depends(require_roles(*MANAGE))) -> ReplayOut:
    """FR46.13: the path the vehicle drove on this trip."""
    trip = service.get_or_404(session, Trip, trip_id, "Trip")
    points = list(session.scalars(select(Position).where(Position.trip_id == trip.id).order_by(Position.recorded_at)))
    return ReplayOut(trip=service.trip_out(session, trip), path=[service.position_out(p) for p in points],
                     driven_km=round(path_km([(p.lat, p.lng) for p in points]), 2))


# ---------------------------------------------------------------- positions (FR46.9-FR46.11)

def _driver_fix(session: Session, user_id: uuid.UUID, company_id: uuid.UUID, fix: PositionIn) -> dict:
    trip = service.in_progress_trip_for(session, driver_id=user_id)
    if trip is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your location is only shared while one of your trips is in progress.")
    vehicle = session.get(Vehicle, trip.vehicle_id)
    return service.record_position(session, company_id, vehicle, trip, user_id, fix, "phone")


@router.post("/positions", status_code=status.HTTP_201_CREATED)
def post_position(fix: PositionIn, session: Session = Depends(get_session), user: User = Depends(require_roles("driver"))) -> dict:
    """REST fallback for a driver's phone when the WebSocket is not connected."""
    update = _driver_fix(session, user.id, user.company_id, fix)
    hub.publish(user.company_id, update)
    return update


def _tracker_fix(params: dict) -> tuple[str, PositionIn]:
    key = params.get("id") or params.get("deviceid") or ""
    try:
        lat, lng = float(params["lat"]), float(params.get("lon", params.get("lng")))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "lat and lon are required.") from None
    when = None
    if params.get("timestamp"):
        raw = str(params["timestamp"])
        try:
            when = datetime.fromtimestamp(float(raw) / (1000 if float(raw) > 1e11 else 1), tz=timezone.utc)
        except ValueError:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00"))

    def num(name: str) -> float | None:
        try:
            return float(params[name]) if params.get(name) not in (None, "") else None
        except ValueError:
            return None

    speed = num("speed")
    try:
        fix = PositionIn(lat=lat, lng=lng, accuracy_m=num("accuracy"), heading=num("bearing") or num("heading"),
                         speed_kmh=round(speed * 1.852, 1) if speed is not None else None, recorded_at=when)  # OsmAnd sends knots
    except ValidationError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid position.") from None
    return key, fix


@router.api_route("/tracker", methods=["GET", "POST"], response_class=PlainTextResponse, include_in_schema=True)
async def tracker(request: Request) -> str:
    """FR46.10: positions from a GPS tracker or the Traccar Client app (OsmAnd protocol).

    Point the device at  https://<api host>/api/v1/fleet/tracker  with the vehicle's tracker key
    as the device identifier. Parameters: id, lat, lon, timestamp, speed (knots), bearing, accuracy.
    """
    params = dict(request.query_params)
    if request.method == "POST":
        body = (await request.body()).decode("utf-8", "replace")
        params |= dict(parse_qsl(body))  # form-encoded body (some trackers post their fields)
    key, fix = _tracker_fix(params)

    def work() -> tuple[uuid.UUID, dict]:
        with SessionLocal() as session, session.begin():
            row = session.execute(text("SELECT vehicle_id, company_id FROM fleet_tracker_vehicle(:k)"), {"k": key}).first() if key else None
            if row is None:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown tracker key.")
            set_current_company(session, row.company_id)
            vehicle = session.get(Vehicle, row.vehicle_id)
            trip = service.in_progress_trip_for(session, vehicle_id=vehicle.id)
            return row.company_id, service.record_position(session, row.company_id, vehicle, trip,
                                                           trip.driver_id if trip else None, fix, "tracker")

    company_id, update = await run_in_threadpool(work)
    await hub.broadcast(company_id, update)
    return "OK"


@router.websocket("/ws/driver")
async def driver_socket(ws: WebSocket, token: str | None = None) -> None:
    """FR46.9: a driver's phone streams {lat, lng, accuracy_m, speed_kmh, heading, recorded_at}."""
    who = await run_in_threadpool(authenticate, token, ("driver",))
    if who is None:
        await ws.close(code=4401)
        return
    user_id, company_id = who
    await ws.accept()

    def work(data: dict) -> dict:
        fix = PositionIn.model_validate(data)
        with company_session(company_id) as session:
            return _driver_fix(session, user_id, company_id, fix)

    try:
        while True:
            data = await ws.receive_json()
            try:
                update = await run_in_threadpool(work, data)
            except HTTPException as error:
                await ws.send_json({"type": "error", "detail": error.detail})
                continue
            except ValidationError:
                await ws.send_json({"type": "error", "detail": "Invalid position."})
                continue
            await hub.broadcast(company_id, update)
            await ws.send_json({"type": "ack", "next_stop": update["next_stop"], "arrived_stop_id": update["arrived_stop_id"]})
    except WebSocketDisconnect:
        return


@router.websocket("/ws/live")
async def live_socket(ws: WebSocket, token: str | None = None) -> None:
    """FR46.12: owners' and managers' live maps receive every position and alert as it happens."""
    who = await run_in_threadpool(authenticate, token, ("owner", "manager"))
    if who is None:
        await ws.close(code=4401)
        return
    _, company_id = who
    await ws.accept()
    await hub.join(company_id, ws)
    try:
        await ws.send_json({"type": "hello"})
        while True:
            await ws.receive_text()  # pings from the browser; nothing else is expected
    except WebSocketDisconnect:
        pass
    finally:
        hub.leave(company_id, ws)


# ---------------------------------------------------------------- live map and alerts (FR46.12, FR46.15)

def _alerts(session: Session, user: User) -> tuple[list[Alert], dict[uuid.UUID, Trip]]:
    today = company_today(session, user.company_id)
    alerts, by_vehicle = [], {}
    for trip in service.open_trips_today(session, today):
        alerts += service.trip_alerts(session, trip)
        if trip.status == "in_progress" or trip.vehicle_id not in by_vehicle:
            by_vehicle[trip.vehicle_id] = trip
    return alerts, by_vehicle


@router.get("/live", response_model=LiveSnapshot)
def live(session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> LiveSnapshot:
    now = service.utcnow()
    alerts, trips = _alerts(session, user)
    latest = {
        p.vehicle_id: p for p in session.scalars(
            select(Position).distinct(Position.vehicle_id).order_by(Position.vehicle_id, Position.recorded_at.desc())
        )
    }
    vehicles = []
    for v in session.scalars(select(Vehicle).where(Vehicle.is_active.is_(True)).order_by(Vehicle.name)):
        pos, trip = latest.get(v.id), trips.get(v.id)
        view = service.trip_out(session, trip) if trip else None
        nxt = next((s for s in view.stops if s.id == view.next_stop_id), None) if view else None
        vehicles.append(LiveVehicle(
            vehicle_id=v.id, name=v.name, plate_number=v.plate_number, kind=v.kind,
            position=service.position_out(pos) if pos else None,
            seconds_since_fix=int((now - pos.recorded_at).total_seconds()) if pos else None,
            trip_id=trip.id if trip else None, trip_status=trip.status if trip else None,
            driver_name=view.driver_name if view else None, next_stop=nxt,
            stops_done=sum(s.status in ("done", "skipped") for s in view.stops) if view else 0,
            stops_total=len(view.stops) if view else 0,
        ))
    places = [service.place_out(p) for p in session.scalars(select(Place).where(Place.is_active.is_(True)))]
    return LiveSnapshot(at=now, vehicles=vehicles, alerts=alerts, places=places)


@router.get("/alerts", response_model=list[Alert])
def alerts(session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> list[Alert]:
    return _alerts(session, user)[0]


# ---------------------------------------------------------------- route planning (FR46.16)

@router.get("/bookings-for-day", response_model=list[BookingStopHint])
def bookings_for_day(day: date, session: Session = Depends(get_session), _: User = Depends(require_roles(*MANAGE))) -> list[BookingStopHint]:
    """That day's confirmed events, with the saved place whose name matches the venue."""
    rows = session.execute(
        select(Booking, Client.name).join(Client, Client.id == Booking.client_id)
        .where(Booking.event_date == day, Booking.status.in_(("confirmed", "in_progress")))
        .order_by(Booking.start_time)
    ).all()
    places = list(session.scalars(select(Place).where(Place.is_active.is_(True))))

    def match(venue: str) -> uuid.UUID | None:
        v = venue.lower()
        hit = next((p for p in places if p.name.lower() == v), None) or next(
            (p for p in places if p.name.lower() in v or v in p.name.lower()), None)
        return hit.id if hit else None

    return [
        BookingStopHint(booking_id=b.id, label=f"{name}: {b.event_type.replace('_', ' ')}", venue=b.venue,
                        start_time=b.start_time, guest_count=b.guest_count, suggested_place_id=match(b.venue))
        for b, name in rows
    ]


@router.post("/plan", response_model=PlanOut)
def plan_routes(body: PlanIn, session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> PlanOut:
    """Propose routes. Nothing is saved: a manager approves the proposal with POST /fleet/plan/approve."""
    zone = company_zone(session, user.company_id)
    start = service.local_dt(body.trip_date, body.start_time, zone)
    depot = service.get_or_404(session, Place, body.depot_place_id, "Depot")
    vehicles = [service.get_or_404(session, Vehicle, vid, "Vehicle") for vid in dict.fromkeys(body.vehicle_ids)]
    if any(not v.is_active for v in vehicles):
        raise HTTPException(status.HTTP_409_CONFLICT, "A deactivated vehicle cannot be planned.")
    places = [service.get_or_404(session, Place, s.place_id, "Stop place") for s in body.stops]

    def offset(t) -> int | None:
        return None if t is None else round((service.local_dt(body.trip_date, t, zone) - start).total_seconds() / 60)

    stops = [PlanStop(str(i), p.lat, p.lng, offset(s.window_start), offset(s.window_end), s.service_minutes, s.load_kg)
             for i, (s, p) in enumerate(zip(body.stops, places))]
    fleet = [PlanVehicle(str(v.id), v.capacity_kg) for v in vehicles]
    eta = get_eta_model()
    minutes = lambda kms: list(eta.minutes_many(kms, start))  # noqa: E731
    t0 = clock.time()
    best = solve((depot.lat, depot.lng), fleet, stops, minutes, body.return_to_depot, PLAN_TIME_LIMIT_S)
    solve_seconds = clock.time() - t0
    base = first_come_baseline((depot.lat, depot.lng), fleet, stops, minutes, body.return_to_depot)
    by_id = {str(v.id): v for v in vehicles}

    def routes(plan) -> list[PlannedRoute]:
        out = []
        for r in plan.routes:
            v = by_id[r.vehicle]
            pts = [(depot.lat, depot.lng)] + [(places[int(s.key)].lat, places[int(s.key)].lng) for s in r.stops]
            if body.return_to_depot and r.stops:
                pts.append((depot.lat, depot.lng))
            out.append(PlannedRoute(
                vehicle_id=v.id, vehicle_name=v.name, driver_id=v.default_driver_id,
                stops=[PlannedStop(index=int(s.key), place_name=places[int(s.key)].name, arrival=start + timedelta(minutes=s.arrival),
                                   wait_minutes=s.wait, late_minutes=s.late_by) for s in r.stops],
                drive_minutes=r.drive_minutes, km=round(path_km(pts), 1), load_kg=r.load_kg,
                back_at=start + timedelta(minutes=r.end_minutes) if r.stops else None,
            ))
        return out

    def summary(plan) -> PlanSummary:
        return PlanSummary(method=plan.method, drive_minutes=plan.drive_minutes, stops_on_time=plan.on_time_stops,
                           stops_late=plan.late_stops, stops_unassigned=len(plan.unassigned))

    def reason(index: int) -> str:
        stop, s = stops[index], body.stops[index]
        kind, value = why_unassigned((depot.lat, depot.lng), fleet, stop, minutes)
        if kind == "capacity":
            return (f"its load of {stop.load_kg:,} kg is more than the biggest vehicle chosen can carry ({value:,} kg). "
                    "Split it into smaller stops or add a bigger vehicle.")
        if kind == "too_early":
            leave = body.start_time.strftime("%H:%M")
            if stop.window_end is not None and stop.window_end < 0:
                return (f"it must be reached by {s.window_end.strftime('%H:%M')}, but the vehicles only leave at {leave}. "
                        "Change the window or the leaving time.")
            return (f"it is about {value} min from the depot, so leaving at {leave} it cannot arrive by "
                    f"{s.window_end.strftime('%H:%M')}. Leave earlier or widen the window.")
        return "it fits on its own but not together with the other stops' windows. Add a vehicle, widen a window or leave earlier."

    saving = (1 - best.drive_minutes / base.drive_minutes) * 100 if base.drive_minutes else 0.0
    return PlanOut(
        routes=routes(best), unassigned=[int(k) for k in best.unassigned],
        unassigned_reasons={int(k): reason(int(k)) for k in best.unassigned}, optimised=summary(best), baseline=summary(base),
        baseline_routes=routes(base), saving_pct=round(saving, 1), solve_seconds=round(solve_seconds, 2),
    )


@router.post("/plan/approve", response_model=list[TripOut], status_code=status.HTTP_201_CREATED)
def approve_plan(body: list[TripIn], session: Session = Depends(get_session), user: User = Depends(require_roles(*MANAGE))) -> list[TripOut]:
    """Human approval step: the manager sends back the routes they accept (edited or not) and gets trips."""
    if not body:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "There are no routes to approve.")
    try:
        trips = [service.create_trip(session, user, t, from_plan=True) for t in body]
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "The plan could not be saved.") from None
    return [service.trip_out(session, t) for t in trips]


@router.get("/model")
def model_metrics(_: User = Depends(require_roles(*MANAGE))) -> dict:
    """How the ETA model compares with a fixed average speed on held-out trips."""
    return get_eta_model().metrics

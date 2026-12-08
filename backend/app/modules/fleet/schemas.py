import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field, field_validator

VehicleKind = Literal["van", "truck", "pickup", "car", "motorbike", "other"]
PlaceKind = Literal["depot", "venue", "supplier", "other"]
StopPurpose = Literal["deliver", "pickup", "setup", "collect", "other"]


def _strip(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


# ---------------------------------------------------------------- vehicles

class VehicleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    plate_number: str = Field(min_length=2, max_length=20)
    kind: VehicleKind = "van"
    capacity_kg: int | None = Field(default=None, gt=0, le=50000)
    default_driver_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("plate_number")
    @classmethod
    def normalise_plate(cls, v: str) -> str:
        return " ".join(v.upper().split())

    _strip_notes = field_validator("notes")(lambda cls, v: _strip(v))


class VehicleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    plate_number: str | None = Field(default=None, min_length=2, max_length=20)
    kind: VehicleKind | None = None
    capacity_kg: int | None = Field(default=None, gt=0, le=50000)
    default_driver_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @field_validator("plate_number")
    @classmethod
    def normalise_plate(cls, v: str | None) -> str | None:
        return " ".join(v.upper().split()) if v else v


class VehicleOut(BaseModel):
    id: uuid.UUID
    name: str
    plate_number: str
    kind: str
    capacity_kg: int | None
    default_driver_id: uuid.UUID | None
    default_driver_name: str | None
    has_tracker: bool
    notes: str | None
    is_active: bool


class TrackerKeyOut(BaseModel):
    vehicle_id: uuid.UUID
    tracker_key: str
    url_path: str  # append to the API address, e.g. https://host/api/v1/fleet/tracker?id=KEY


class DriverOut(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str | None


# ---------------------------------------------------------------- places

class PlaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: PlaceKind = "venue"
    address: str | None = Field(default=None, max_length=300)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class PlaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: PlaceKind | None = None
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_active: bool | None = None


class PlaceOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    address: str | None
    lat: float
    lng: float
    is_active: bool


# ---------------------------------------------------------------- trips

class StopIn(BaseModel):
    place_id: uuid.UUID
    booking_id: uuid.UUID | None = None
    purpose: StopPurpose = "deliver"
    load_kg: int = Field(default=0, ge=0, le=50000)
    window_start: time | None = None  # local time on the trip date
    window_end: time | None = None
    service_minutes: int = Field(default=15, ge=0, le=600)
    note: str | None = Field(default=None, max_length=300)

    @field_validator("window_end")
    @classmethod
    def end_after_start(cls, v: time | None, info) -> time | None:
        start = info.data.get("window_start")
        if v is not None and start is not None and v < start:
            raise ValueError("The window must end after it starts.")
        return v


class TripIn(BaseModel):
    vehicle_id: uuid.UUID
    driver_id: uuid.UUID
    start_place_id: uuid.UUID
    trip_date: date
    start_time: time  # local time
    stops: list[StopIn] = Field(min_length=1, max_length=40)
    notes: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class StopOut(BaseModel):
    id: uuid.UUID
    seq: int
    place_id: uuid.UUID
    place_name: str
    address: str | None
    lat: float
    lng: float
    booking_id: uuid.UUID | None
    booking_label: str | None
    purpose: str
    load_kg: int
    window_start: datetime | None
    window_end: datetime | None
    service_minutes: int
    planned_arrival: datetime | None
    eta: datetime | None
    arrived_at: datetime | None
    departed_at: datetime | None
    status: str
    note: str | None
    late: bool  # planned or estimated arrival after the window closes


class TripOut(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_name: str
    plate_number: str
    driver_id: uuid.UUID
    driver_name: str
    start_place: PlaceOut
    trip_date: date
    planned_start: datetime
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    cancel_reason: str | None
    planned_minutes: int | None
    planned_km: float | None
    from_plan: bool
    notes: str | None
    stops: list[StopOut]
    warnings: list[str] = []
    next_stop_id: uuid.UUID | None = None
    directions_url: str | None = None


# ---------------------------------------------------------------- positions and live view

class PositionIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)
    speed_kmh: float | None = Field(default=None, ge=0, le=300)
    heading: float | None = Field(default=None, ge=0, le=360)
    recorded_at: datetime | None = None


class PositionOut(BaseModel):
    lat: float
    lng: float
    accuracy_m: float | None
    speed_kmh: float | None
    heading: float | None
    source: str
    recorded_at: datetime


class Alert(BaseModel):
    kind: Literal["late_arrival", "lost_signal", "late_departure"]
    trip_id: uuid.UUID
    vehicle_name: str
    driver_name: str
    message: str
    stop_id: uuid.UUID | None = None


class LiveVehicle(BaseModel):
    vehicle_id: uuid.UUID
    name: str
    plate_number: str
    kind: str
    position: PositionOut | None
    seconds_since_fix: int | None
    trip_id: uuid.UUID | None
    trip_status: str | None
    driver_name: str | None
    next_stop: StopOut | None
    stops_done: int = 0
    stops_total: int = 0


class LiveSnapshot(BaseModel):
    at: datetime
    vehicles: list[LiveVehicle]
    alerts: list[Alert]
    places: list[PlaceOut]


class ReplayOut(BaseModel):
    trip: TripOut
    path: list[PositionOut]
    driven_km: float


# ---------------------------------------------------------------- route planning

class PlanIn(BaseModel):
    trip_date: date
    start_time: time
    depot_place_id: uuid.UUID
    vehicle_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    stops: list[StopIn] = Field(min_length=1, max_length=40)
    return_to_depot: bool = True


class PlannedStop(BaseModel):
    index: int  # position of the stop in the request's list
    place_name: str
    arrival: datetime
    wait_minutes: int
    late_minutes: int = 0


class PlannedRoute(BaseModel):
    vehicle_id: uuid.UUID
    vehicle_name: str
    driver_id: uuid.UUID | None
    stops: list[PlannedStop]
    drive_minutes: int
    km: float
    load_kg: int
    back_at: datetime | None


class PlanSummary(BaseModel):
    method: str
    drive_minutes: int
    stops_on_time: int
    stops_late: int
    stops_unassigned: int


class PlanOut(BaseModel):
    routes: list[PlannedRoute]
    unassigned: list[int]
    unassigned_reasons: dict[int, str] = {}  # stop index -> why it was not fitted, in plain words
    optimised: PlanSummary
    baseline: PlanSummary
    baseline_routes: list[PlannedRoute]
    saving_pct: float
    solve_seconds: float


class BookingStopHint(BaseModel):
    booking_id: uuid.UUID
    label: str
    venue: str
    start_time: time | None
    guest_count: int
    suggested_place_id: uuid.UUID | None

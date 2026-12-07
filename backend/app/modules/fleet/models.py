import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKeyConstraint, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TenantMixin

VEHICLE_KINDS = ("van", "truck", "pickup", "car", "motorbike", "other")
PLACE_KINDS = ("depot", "venue", "supplier", "other")
TRIP_STATUSES = ("planned", "in_progress", "completed", "cancelled")
STOP_STATUSES = ("pending", "arrived", "done", "skipped")
STOP_PURPOSES = ("deliver", "pickup", "setup", "collect", "other")


class Vehicle(IdMixin, TenantMixin, Base):
    __tablename__ = "fleet_vehicles"
    __table_args__ = (ForeignKeyConstraint(["default_driver_id", "company_id"], ["users.id", "users.company_id"]),)

    name: Mapped[str] = mapped_column(Text, nullable=False)
    plate_number: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="van")
    capacity_kg: Mapped[int | None] = mapped_column(Integer)
    default_driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    tracker_key: Mapped[str | None] = mapped_column(Text, unique=True)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Place(IdMixin, TenantMixin, Base):
    __tablename__ = "fleet_places"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="venue")
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Trip(IdMixin, TenantMixin, Base):
    __tablename__ = "fleet_trips"
    __table_args__ = (
        ForeignKeyConstraint(["vehicle_id", "company_id"], ["fleet_vehicles.id", "fleet_vehicles.company_id"]),
        ForeignKeyConstraint(["driver_id", "company_id"], ["users.id", "users.company_id"]),
        ForeignKeyConstraint(["start_place_id", "company_id"], ["fleet_places.id", "fleet_places.company_id"]),
        ForeignKeyConstraint(["created_by", "company_id"], ["users.id", "users.company_id"]),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    start_place_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="planned")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    planned_minutes: Mapped[int | None] = mapped_column(Integer)
    planned_km: Mapped[float | None] = mapped_column(Float)
    from_plan: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Stop(IdMixin, TenantMixin, Base):
    __tablename__ = "fleet_stops"
    __table_args__ = (
        ForeignKeyConstraint(["trip_id", "company_id"], ["fleet_trips.id", "fleet_trips.company_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["place_id", "company_id"], ["fleet_places.id", "fleet_places.company_id"]),
        ForeignKeyConstraint(["booking_id", "company_id"], ["bookings.id", "bookings.company_id"]),
    )

    trip_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    place_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    purpose: Mapped[str] = mapped_column(Text, nullable=False, default="deliver")
    load_kg: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    service_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    planned_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    note: Mapped[str | None] = mapped_column(Text)


class Position(IdMixin, TenantMixin, Base):
    __tablename__ = "fleet_positions"
    __table_args__ = (
        ForeignKeyConstraint(["vehicle_id", "company_id"], ["fleet_vehicles.id", "fleet_vehicles.company_id"]),
        ForeignKeyConstraint(["trip_id", "company_id"], ["fleet_trips.id", "fleet_trips.company_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["driver_id", "company_id"], ["users.id", "users.company_id"]),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

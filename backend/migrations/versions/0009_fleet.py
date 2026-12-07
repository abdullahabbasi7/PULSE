"""M6 Fleet Telemetry & Route Optimisation: vehicles, places, trips, stops and GPS positions.

Revision ID: 0009_fleet
Revises: 0008_user_profiles
Create Date: 2026-12-07

* fleet_vehicles: the company's vans, trucks and cars. A vehicle may carry a secret tracker
  key so that an off-the-shelf GPS tracker (or the Traccar Client app) can report its position.
* fleet_places: named points with coordinates: the depot (kitchen or warehouse), venues, suppliers.
* fleet_trips: one vehicle and one driver leaving a start place on a date.
* fleet_stops: the ordered stops of a trip, each with an optional booking, time window and
  minutes needed on site, plus planned, estimated and actual arrival times.
* fleet_positions: every GPS fix received, from a driver's phone or a vehicle's tracker.

The Phase 2 modules (M4, M5, M6) each branch from 0008, so run `alembic upgrade heads`.
"""

from alembic import op

revision = "0009_fleet"
down_revision = "0008_user_profiles"
branch_labels = None
depends_on = None

APP_ROLE = "pulse_app"


def tenant(table: str) -> list[str]:
    return [
        f"CREATE INDEX {table}_company_id_idx ON {table} (company_id)",
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"""CREATE POLICY company_isolation ON {table}
            USING (company_id = app_current_company())
            WITH CHECK (company_id = app_current_company())""",
    ]


UPGRADE = [
    """
    CREATE TABLE fleet_vehicles (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        name text NOT NULL CHECK (length(trim(name)) > 0),
        plate_number text NOT NULL CHECK (length(trim(plate_number)) > 0),
        kind text NOT NULL DEFAULT 'van' CHECK (kind IN ('van', 'truck', 'pickup', 'car', 'motorbike', 'other')),
        capacity_kg integer CHECK (capacity_kg IS NULL OR capacity_kg > 0),
        default_driver_id uuid,
        tracker_key text UNIQUE,
        notes text,
        is_active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        UNIQUE (company_id, plate_number),
        FOREIGN KEY (default_driver_id, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("fleet_vehicles"),
    """
    CREATE TABLE fleet_places (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        name text NOT NULL CHECK (length(trim(name)) > 0),
        kind text NOT NULL DEFAULT 'venue' CHECK (kind IN ('depot', 'venue', 'supplier', 'other')),
        address text,
        lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
        lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180),
        is_active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id)
    )
    """,
    *tenant("fleet_places"),
    """
    CREATE TABLE fleet_trips (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        vehicle_id uuid NOT NULL,
        driver_id uuid NOT NULL,
        start_place_id uuid NOT NULL,
        trip_date date NOT NULL,
        planned_start timestamptz NOT NULL,
        status text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
        started_at timestamptz,
        ended_at timestamptz,
        cancel_reason text,
        planned_minutes integer,
        planned_km double precision,
        from_plan boolean NOT NULL DEFAULT false,
        notes text,
        created_by uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        FOREIGN KEY (vehicle_id, company_id) REFERENCES fleet_vehicles (id, company_id),
        FOREIGN KEY (driver_id, company_id) REFERENCES users (id, company_id),
        FOREIGN KEY (start_place_id, company_id) REFERENCES fleet_places (id, company_id),
        FOREIGN KEY (created_by, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("fleet_trips"),
    "CREATE INDEX fleet_trips_date_idx ON fleet_trips (trip_date)",
    "CREATE INDEX fleet_trips_driver_idx ON fleet_trips (driver_id, status)",
    """
    CREATE TABLE fleet_stops (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        trip_id uuid NOT NULL,
        seq integer NOT NULL CHECK (seq >= 1),
        place_id uuid NOT NULL,
        booking_id uuid,
        purpose text NOT NULL DEFAULT 'deliver' CHECK (purpose IN ('deliver', 'pickup', 'setup', 'collect', 'other')),
        load_kg integer NOT NULL DEFAULT 0 CHECK (load_kg >= 0),
        window_start timestamptz,
        window_end timestamptz,
        service_minutes integer NOT NULL DEFAULT 15 CHECK (service_minutes BETWEEN 0 AND 600),
        planned_arrival timestamptz,
        eta timestamptz,
        arrived_at timestamptz,
        departed_at timestamptz,
        status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'arrived', 'done', 'skipped')),
        note text,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (trip_id, seq),
        CHECK (window_start IS NULL OR window_end IS NULL OR window_end >= window_start),
        FOREIGN KEY (trip_id, company_id) REFERENCES fleet_trips (id, company_id) ON DELETE CASCADE,
        FOREIGN KEY (place_id, company_id) REFERENCES fleet_places (id, company_id),
        FOREIGN KEY (booking_id, company_id) REFERENCES bookings (id, company_id)
    )
    """,
    *tenant("fleet_stops"),
    "CREATE INDEX fleet_stops_trip_idx ON fleet_stops (trip_id)",
    """
    CREATE TABLE fleet_positions (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        vehicle_id uuid NOT NULL,
        trip_id uuid,
        driver_id uuid,
        lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
        lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180),
        accuracy_m double precision,
        speed_kmh double precision,
        heading double precision,
        source text NOT NULL CHECK (source IN ('phone', 'tracker', 'simulator')),
        recorded_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (vehicle_id, company_id) REFERENCES fleet_vehicles (id, company_id),
        FOREIGN KEY (trip_id, company_id) REFERENCES fleet_trips (id, company_id) ON DELETE CASCADE,
        FOREIGN KEY (driver_id, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("fleet_positions"),
    "CREATE INDEX fleet_positions_vehicle_time_idx ON fleet_positions (vehicle_id, recorded_at DESC)",
    "CREATE INDEX fleet_positions_trip_idx ON fleet_positions (trip_id, recorded_at)",
    # A GPS tracker has no user account and no JWT. It sends its vehicle's secret key; this
    # function, owned by the migration role, finds the vehicle and company for that key only,
    # so the API can then set the company and insert the position under row-level security.
    """
    CREATE FUNCTION fleet_tracker_vehicle(p_key text)
    RETURNS TABLE (vehicle_id uuid, company_id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
        SELECT v.id, v.company_id FROM fleet_vehicles v
        JOIN companies c ON c.id = v.company_id
        WHERE v.tracker_key = p_key AND v.is_active AND c.status = 'active'
    $$
    """,
    "REVOKE ALL ON FUNCTION fleet_tracker_vehicle(text) FROM PUBLIC",
    f"GRANT EXECUTE ON FUNCTION fleet_tracker_vehicle(text) TO {APP_ROLE}",
]

DOWNGRADE = [
    "DROP FUNCTION IF EXISTS fleet_tracker_vehicle(text)",
    "DROP TABLE IF EXISTS fleet_positions",
    "DROP TABLE IF EXISTS fleet_stops",
    "DROP TABLE IF EXISTS fleet_trips",
    "DROP TABLE IF EXISTS fleet_places",
    "DROP TABLE IF EXISTS fleet_vehicles",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)

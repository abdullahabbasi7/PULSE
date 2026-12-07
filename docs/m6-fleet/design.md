# M6 fleet: design

This is the design of Module 6, Fleet Telemetry & Route Optimisation, as built in Increment 3. The requirements it implements are in [requirements.md](requirements.md) and the results of its two AI parts are in [evaluation.md](evaluation.md).

## 1. Where M6 sits

M6 follows the same layout as the other modules. The backend lives in `backend/app/modules/fleet/` and the screens in `frontend/src/modules/fleet/`.

```
Driver's phone (browser)            Owner / manager (browser)          GPS tracker or Traccar Client
  GPS  ──WebSocket /fleet/ws/driver─┐   Live map ◄─WebSocket /fleet/ws/live─┐       │ OsmAnd HTTP
         (REST /fleet/positions     │   Trips, planner ──REST──┐            │       ▼
          when the socket is down)  ▼                          ▼            │  /fleet/tracker?id=KEY
                              ┌───────────────────── FastAPI ──────────────┴──────────────┐
                              │ routes.py   REST, WebSockets, tracker endpoint            │
                              │ service.py  trips, positions, geofence, ETAs, alerts      │
                              │ live.py     per-company hub that pushes updates to maps   │
                              │ ai/eta.py   travel-time model (gradient-boosted trees)    │
                              │ ai/planner.py  OR-Tools vehicle routing + baseline        │
                              └───────────────────────────┬───────────────────────────────┘
                                                          ▼
                              PostgreSQL 16 with row-level security (fleet_* tables)
```

M6 reads two things from other modules. Stops can be linked to M1 bookings, and when a trip starts, every linked event that is still "scheduled" moves to "dispatched" on the M1 live board, with a line in the booking's history. Drivers are ordinary PULSE users with the driver role, which the platform base already had.

## 2. Data model

Migration `0009_fleet` adds five tables. Every one has `company_id`, an index on it, and the same `company_isolation` row-level security policy as the earlier modules. Foreign keys include `company_id`, so a row can only point at rows of the same company.

| Table | Purpose | Main columns |
|---|---|---|
| `fleet_vehicles` | The company's vans, trucks and cars | name, plate_number (unique per company), kind, capacity_kg, default_driver_id, tracker_key (unique, nullable), notes, is_active |
| `fleet_places` | Depot, venues, suppliers | name, kind, address, lat, lng, is_active |
| `fleet_trips` | One vehicle and one driver on a date | vehicle_id, driver_id, start_place_id, trip_date, planned_start, status, started_at, ended_at, cancel_reason, planned_minutes, planned_km, from_plan, notes, created_by |
| `fleet_stops` | Ordered stops of a trip | trip_id, seq, place_id, booking_id, purpose, load_kg, window_start, window_end, service_minutes, planned_arrival, eta, arrived_at, departed_at, status, note |
| `fleet_positions` | Every GPS fix received | vehicle_id, trip_id, driver_id, lat, lng, accuracy_m, speed_kmh, heading, source (phone, tracker, simulator), recorded_at |

A GPS tracker has no user account, so it cannot send a JWT. The migration adds one `SECURITY DEFINER` function, `fleet_tracker_vehicle(key)`, which returns only the vehicle and company for a valid key of an active vehicle in an active company. The tracker endpoint calls it, sets the company on the session, and then stores the position under row-level security like any other request. The app role has no other way round the policies.

Times are stored as `timestamptz`. The API takes trip times and windows as local times on the trip date and converts them with the company's time zone, so a caterer in Dubai and one in Islamabad both type the times they see on the clock.

## 3. Trip and stop states

```
trip:  planned ──start──► in_progress ──last stop done or skipped──► completed
          └──────────────cancel (with a reason)─────────────► cancelled ◄──┘

stop:  pending ──arrive (button, or a fix within 150 m)──► arrived ──done──► done
          └────────────────────────skip (with a reason)─────────────────► skipped
```

A trip cannot start while its vehicle or its driver is already on another trip in progress.

## 4. API

All routes are under `/api/v1/fleet`. "Manage" means owner or manager.

| Method and path | Who | What it does | FR |
|---|---|---|---|
| `GET, POST /vehicles`, `PATCH /vehicles/{id}` | Manage | List, register and edit vehicles; deactivate | 46.1 |
| `POST, DELETE /vehicles/{id}/tracker-key` | Manage | Make a new tracker key (the old one stops working) or remove it | 46.10 |
| `GET /drivers` | Manage | Active users with the driver role | 46.3 |
| `GET, POST /places`, `PATCH /places/{id}` | Manage | Depot and venues with coordinates | 46.2 |
| `GET /trips?day=`, `POST /trips` | Manage | Trips for a day; create a trip with planned arrival times and window warnings | 46.3, 46.4 |
| `GET /my/trips` | Driver | The driver's trip in progress and planned trips | 46.5 |
| `GET /trips/{id}` | Manage, own driver | One trip, with the next stop and a Google Maps directions link | 46.5 |
| `POST /trips/{id}/start` | Manage, own driver | Start; marks linked events as dispatched in M1 | 46.6 |
| `POST /trips/{id}/stops/{stop}/arrive`, `/done`, `/skip` | Manage, own driver | Record progress at a stop; skipping needs a reason | 46.6 |
| `POST /trips/{id}/cancel` | Manage | Cancel with a reason | 46.8 |
| `GET /trips/{id}/replay` | Manage | Path driven, distance, planned vs actual arrivals | 46.13 |
| `POST /positions` | Driver | One GPS fix (fallback when the socket is down) | 46.9, 46.11 |
| `WS /ws/driver?token=` | Driver | Stream of GPS fixes; each gets back the next stop and ETA | 46.9 |
| `GET, POST /tracker?id=KEY&lat=&lon=…` | Tracker key | OsmAnd protocol used by GPS trackers and Traccar Client | 46.10 |
| `GET /live` | Manage | Every vehicle's latest position, trip, next stop and ETA, plus alerts and places | 46.12, 46.14, 46.15 |
| `WS /ws/live?token=` | Manage | Pushes each position and alert to open maps | 46.12 |
| `GET /alerts` | Manage | Late arrival, lost signal and late departure alerts | 46.15 |
| `GET /bookings-for-day?day=` | Manage | That day's confirmed events, with the saved place matching each venue | 46.16 |
| `POST /plan` | Manage | Proposed routes, with the baseline for comparison; saves nothing | 46.16 |
| `POST /plan/approve` | Manage | Creates the approved routes as trips | 46.16 |
| `GET /model` | Manage | ETA model accuracy against the fixed-speed baseline | 46.14 |

Browsers cannot put an `Authorization` header on a WebSocket, so both sockets take the access token as a `token` query parameter and check it the same way as the REST routes (valid token, active user, active company, right role). A socket that fails the check is closed with code 4401.

## 5. Main sequences

Live position from a driver's phone:

1. The driver taps "Start trip", then "Share my location". The browser asks for location permission.
2. `watchPosition` gives fixes. The page sends one every 10 seconds, or sooner once the phone has moved 25 metres, over `/ws/driver`.
3. The server checks the fix (FR46.11), stores it against the driver's trip in progress, and checks the 150-metre circle round the next stop. Inside it, the stop is marked arrived.
4. It re-estimates the arrival time at every remaining stop with the ETA model (Section 6), and works out the trip's alerts.
5. It sends the update to every live map of that company through the hub, and replies to the phone with the next stop and its ETA.

If the socket is down, step 2 uses `POST /positions` instead, and the live map falls back to fetching `/live` every 15 seconds.

Planning a day's routes:

1. The manager picks the date, departure time, depot and vehicles, and adds stops. "Add this day's events" fills them from M1's confirmed bookings, with windows ending 45 minutes before each event starts and a load estimate from the guest count.
2. `POST /plan` builds a travel-time matrix with the ETA model at the departure hour, runs OR-Tools with a 3-second limit, and runs the first-come baseline on the same matrix.
3. The page draws the routes on the map and shows both methods side by side, with any stop that could not be fitted.
4. The manager chooses a driver for each route and approves. `POST /plan/approve` creates the trips, marked `from_plan`. Until then nothing is saved (the "human approval" rule in Section 3.3.3 of the SRS).

## 6. The AI parts

Travel-time (ETA) model, `ai/eta.py`. PULSE does not pay for a road-routing service, so it estimates driving minutes from the straight-line distance, the hour and the day of the week. The model is a `HistGradientBoostingRegressor` trained on log(minutes). Its features are the distance, log distance, the hour (raw and as sine and cosine), the weekday, and flags for Friday and Sunday. Training data comes from a trip simulator written for South Asian cities: short trips wind through streets (more detour, lower speed), long ones use highways, and traffic is heavier in the morning and evening rush, around Friday prayers and on wedding-season evenings. The baseline is the dispatcher's rule of thumb, road distance equals 1.3 times the straight line at 30 km/h. Trips that PULSE completes record their real start and arrival times, so the model can later be retrained on a company's own history.

Route planner, `ai/planner.py`. This is a vehicle routing problem with time windows and capacities, solved with Google OR-Tools. The cost of an arc is its driving time. A time dimension adds the minutes spent at each stop and allows waiting of up to 4 hours. Each stop's window is a hard constraint, and each vehicle's load is limited to its capacity. Every stop sits in a disjunction with a large penalty, so the solver drops a stop only when it truly cannot fit; dropped stops are listed for the manager. The first solution comes from "path cheapest arc" and is then improved by guided local search until the time limit. The baseline is "first come, first served": stops are taken in order of their window, and each goes to the vehicle that can reach it soonest.

## 7. Design decisions

| Decision | Why |
|---|---|
| Plain latitude and longitude columns, distances in Python | A few hundred points per company per day need no spatial index, and it avoids adding PostGIS next to M4's pgvector image. |
| Straight-line distance plus a learned model, not a routing API | No per-request cost or API key, works offline in a Codespace, and the model learns the detour and the traffic. Directions for the driver come from the phone's own maps app. |
| WebSockets with a REST and polling fallback | Positions reach the map within a second when the socket works, and the screens still work behind proxies that block sockets. |
| One in-process hub per API worker | Simple and enough for the 100-user target. Scaling to several workers would need a broker such as Redis pub/sub; this is noted in `live.py`. |
| Positions from a phone only during a trip in progress | A driver is never tracked off duty, which matters under PECA 2016 and GDPR. A tracker belongs to the vehicle, not the person, so it reports at any time. |
| OsmAnd protocol for trackers | It is supported by Traccar Client (free, Android and iOS) and by many cheap hardware trackers through a Traccar server, so a caterer can start without buying hardware. |
| The planner proposes and a manager approves | Matches the project rule that the AI recommends and staff decide. The manager can change drivers before approving. |

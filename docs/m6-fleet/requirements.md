# M6 Fleet Telemetry & Route Optimisation: detailed requirements

Owner: Atiqa Jabeen. Increment 3 (FYP-I final, due 15 January 2027).

Chapter 3 of the mid-term report lists M6 as one line, FR46: "The system shall show the live position of each vehicle on a map, send every driver the next destination, and plan routes with several stops." Chapter 1 adds arrival estimates, alerts for late vehicles, and two sources of position: the driver's phone browser, or an off-the-shelf GPS tracker. This document breaks FR46 into the detailed requirements that the increment implements. They are numbered FR46.1 to FR46.17 so that they slot into Table 3.1 without renumbering FR47 to FR52.

The wording follows the rest of Table 3.1: each requirement is one testable "shall" statement. The column on the right names the automated test that checks it (all in `backend/tests/test_fleet.py` unless stated otherwise).

## Terms

- Vehicle: a van, truck, pickup, car or motorbike the company uses to carry food, crockery, equipment or staff.
- Place: a named point on the map with coordinates. A place is a depot (the company's kitchen or warehouse), a venue, a supplier or something else.
- Trip: one vehicle and one driver leaving a start place on a given date and visiting an ordered list of stops.
- Stop: a place on a trip, optionally tied to a booking, with an optional time window (earliest and latest arrival) and the minutes needed there to unload or set up.
- Position: one GPS fix (latitude, longitude, accuracy, speed, heading, time) from a driver's phone or a vehicle's tracker.
- ETA: the estimated time of arrival at a stop.

## Functional requirements

### Fleet records

| ID | Requirement | Test |
|---|---|---|
| FR46.1 | The system shall let owners and managers register vehicles with a name, registration (plate) number, type, load capacity in kilograms, a default driver and notes; shall refuse a plate number already registered in the same company; and shall let them deactivate a vehicle, after which it cannot be put on a new trip. | `test_vehicle_register_and_duplicate_plate` |
| FR46.2 | The system shall let owners and managers save places with a name, address, type and coordinates, chosen by clicking on the map or typed as latitude and longitude, and shall refuse coordinates outside the valid range. | `test_places_validate_coordinates` |

### Trips and the driver's screen

| ID | Requirement | Test |
|---|---|---|
| FR46.3 | The system shall let owners and managers create a trip for a date with a vehicle, a driver (a user with the driver role), a start place, a planned start time and an ordered list of stops; each stop names a place and may name a booking, a time window and the minutes needed on site. | `test_trip_lifecycle_and_driver_screen` |
| FR46.4 | The system shall work out, when a trip is saved, the planned arrival time at every stop from the planned start, the travel time between stops and the time spent at each stop, and shall warn about any stop whose planned arrival falls after the end of its time window. | `test_trip_plan_times_and_window_warning` |
| FR46.5 | The system shall show each driver only their own trips, and for the trip in progress the next destination with its address, time window, ETA and a button that opens turn-by-turn directions in the phone's maps app. | `test_trip_lifecycle_and_driver_screen` |
| FR46.6 | The system shall let the driver start a trip, mark arrival at a stop, mark the stop done or skipped (skipping needs a reason), and shall end the trip when the last stop is done or skipped; it shall refuse to start a trip while the same vehicle or the same driver is already on another trip in progress. | `test_trip_lifecycle_and_driver_screen`, `test_cannot_start_two_trips_with_one_vehicle` |
| FR46.7 | The system shall mark the driver as arrived at the next stop automatically when a position within 150 metres of that stop is received. | `test_auto_arrival_inside_geofence` |
| FR46.8 | The system shall let owners and managers cancel a trip that has not ended, with a reason. | `test_trip_lifecycle_and_driver_screen` |

### Live tracking

| ID | Requirement | Test |
|---|---|---|
| FR46.9 | The system shall, once the driver taps "Share my location" on a trip in progress, send the phone's GPS position from the browser over a WebSocket connection every 10 seconds or whenever the phone moves more than 25 metres, and shall store positions from a driver only while that driver has a trip in progress. If the WebSocket connection drops, the phone shall send positions over the REST API instead. | `test_driver_websocket_stream`, `test_driver_position_needs_trip_in_progress` |
| FR46.10 | The system shall accept positions from a standard GPS tracker or tracking app fitted to a vehicle, using the OsmAnd HTTP protocol (as used by Traccar Client) and a secret tracker key per vehicle that the owner or manager can regenerate; positions with an unknown key shall be refused. | `test_gps_tracker_endpoint` |
| FR46.11 | The system shall refuse positions with impossible coordinates, positions dated more than 5 minutes in the future, and positions whose accuracy is worse than 500 metres. | `test_bad_positions_refused` |
| FR46.12 | The system shall show owners and managers a live map (OpenStreetMap tiles through Leaflet) with each vehicle's latest position, driver, speed, time since the last fix, current trip and next stop with its ETA, and shall push every new position and alert to open maps over a WebSocket within 2 seconds, falling back to polling every 15 seconds. | `test_live_websocket_receives_positions`, `test_live_snapshot` |
| FR46.13 | The system shall let owners and managers replay a trip: the path driven, drawn on the map, the distance driven and the actual arrival time at each stop next to the planned one. | `test_trip_replay` |

### Arrival estimates, alerts and route planning (AI)

| ID | Requirement | Test |
|---|---|---|
| FR46.14 | The system shall estimate the arrival time at every remaining stop of a trip in progress from the vehicle's latest position, the time of day and the day of the week, using a travel-time model that has a lower error than a fixed average speed on held-out trips. | `test_eta_model_beats_fixed_speed`, `test_live_snapshot` |
| FR46.15 | The system shall raise an alert when the ETA at a stop is more than 10 minutes after the end of its time window (late vehicle), when a trip in progress has sent no position for 5 minutes (lost signal), and when a planned trip has not started 15 minutes after its planned start (late departure). | `test_late_alerts` |
| FR46.16 | The system shall propose routes for a day's deliveries: given a depot, the vehicles available and the stops with their time windows, service times and loads, it shall assign stops to vehicles and order them so that time windows and vehicle capacity are met and total driving time is as low as possible, list any stop it cannot fit, and show the result next to a simple first-come baseline. The proposal shall change nothing until a manager approves it, and approving it shall create the trips. | `test_route_planner_beats_baseline`, `test_plan_then_approve_creates_trips` |

### Access and data protection

| ID | Requirement | Test |
|---|---|---|
| FR46.17 | The system shall let only owners and managers manage vehicles, places, trips and plans and see the live map; shall let drivers see and act on only their own trips; and shall keep every fleet table behind row-level security so that no company can see another company's vehicles, places, trips or positions. | `test_driver_sees_only_own_trips`, `test_fleet_is_private_to_each_company` |

## Non-functional targets for M6

These refine the NFRs of Section 3.3 for this module.

- A position sent by a driver appears on an open live map within 2 seconds on a normal connection.
- A route plan for up to 4 vehicles and 20 stops is returned within 5 seconds (the solver has a 3-second time limit).
- ETA error (mean absolute error, minutes) on held-out simulated trips is lower than the fixed-speed baseline.
- Location sharing works in the phone browser on `https://` (or `http://localhost`), with no app to install, on Chrome and Safari.
- Driver screens use large buttons that can be pressed with one hand.
- Positions are recorded only while a trip is in progress (from a driver's phone) or from a tracker the company has fitted to its own vehicle, so a driver is never tracked off duty.

## Out of scope for this increment

- Road-network routing (turn-by-turn directions inside PULSE). The driver opens directions in Google Maps or Apple Maps; PULSE estimates travel time from straight-line distance with a learned model instead of calling a paid routing service.
- Fuel logging, which belongs to the M5 ledger.
- Automatic allocation of vehicles across bookings, which belongs to M8. M6 plans routes for the vehicles a manager picks.

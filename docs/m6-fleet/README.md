# M6 fleet tracking and route planning: run and test

Module 6 (owner: Atiqa Jabeen) shows each vehicle live on a map, gives drivers their next stop, estimates arrival times, raises alerts for late vehicles and proposes the day's routes across several venues.

- Requirements: [requirements.md](requirements.md) (FR46.1 to FR46.17)
- Design: [design.md](design.md) (tables, API, sequences, decisions)
- Evaluation: [evaluation.md](evaluation.md) (ETA model and route planner against their baselines)

## What it does

| Who | Screen | What they can do |
|---|---|---|
| Owner, manager | Fleet & Routes → Live map | See every vehicle on an OpenStreetMap map, its last fix, speed, next stop, ETA and any alert |
| Owner, manager | Fleet & Routes → Trips | Create trips with ordered stops and time windows, see planned arrival times, cancel, replay a trip's path |
| Owner, manager | Fleet & Routes → AI route planner | Add the day's stops (or load the day's events from Bookings), let OR-Tools assign and order them, compare with first-come, approve |
| Owner, manager | Fleet & Routes → Vehicles & places | Register vehicles and drivers, set up a GPS tracker key, pin the depot and venues on the map |
| Driver | Fleet & Routes (My trips) | Start a trip, share location, open directions, mark arrived, done or skipped |

## 1. Run it in a GitHub Codespace

Open the codespace, then in the terminal:

```bash
git fetch origin claude/project-thread-il9gwa
git checkout claude/project-thread-il9gwa
docker compose down              # stop the old stack if it is running (keeps your data)
docker compose up --build        # --build installs OR-Tools and Leaflet, which M6 adds
```

The backend runs `alembic upgrade heads`, which creates the five `fleet_` tables.

In a second terminal, load the demo data:

```bash
docker compose exec backend python -m scripts.seed_demo         # first time only; it also runs the fleet demo
docker compose exec backend python -m scripts.seed_fleet_demo   # if seed_demo was already run before M6
```

This gives Royal Caterers a depot in I-9, the venues of its demo bookings, three vehicles, a trip today for the driver Kashif Ali, and a finished trip yesterday that you can replay.

Open the app (port 5173) and sign in with password `Pulse@Demo2026`:

- as `manager@royal-demo.pk` (or the owner) to see the live map, trips and planner;
- as `driver@royal-demo.pk` to see the driver's screen.

Map tiles load from openstreetmap.org, so the browser needs internet access.

## 2. Watch a van move on the live map

The easiest way is the drive simulator. It signs in as the driver, starts today's trip and sends a position every 2 seconds, moving quickly towards each stop:

```bash
docker compose exec backend python -m scripts.simulate_drive
```

Keep the manager's Live map open while it runs. The van moves without reloading, the ETA changes, the stop turns to "arrived" when the van gets within 150 m, and the script then marks it done. Stop it with Ctrl+C. Use `--speed 1000` to move faster.

To create a fresh trip for the simulator, use Trips → New trip with Kashif Ali as the driver.

## 3. Share location from a real phone

1. In the Codespace's Ports tab, right-click port 5173 and set its visibility to Public, so the phone can open it without a GitHub sign-in. (Set it back to Private afterwards.)
2. Open the forwarded `https://…app.github.dev` address on the phone and sign in as the driver. Location only works on `https://`, which the Codespace address is.
3. Tap Start trip, then turn on Share my location and allow location access.
4. Walk or drive. The manager's live map follows the phone.

## 4. Connect a GPS tracker (optional)

1. Vehicles & places → Tracker next to a vehicle → Make a tracker key.
2. Install Traccar Client (free, Android and iOS) on a phone kept in the vehicle, or use a hardware tracker that speaks the OsmAnd protocol.
3. Set the server URL to `https://<your app address>/api/v1/fleet/tracker` and the device identifier to the key.

You can also try it by hand:

```bash
curl "http://localhost:8000/api/v1/fleet/tracker?id=<key>&lat=33.70&lon=73.05&speed=12"
```

## 5. Tests and evaluation

```bash
cd backend
pytest                               # all backend tests (needs the database running)
pytest tests/test_fleet.py           # only M6 (20 tests)
python -m app.modules.fleet.ai.evaluate 100   # ETA model and route planner against their baselines
```

In the Codespace, run them inside the backend container, for example `docker compose exec backend pytest tests/test_fleet.py`.

## Settings reference

These are constants in `backend/app/modules/fleet/service.py`:

| Setting | Value | Meaning |
|---|---|---|
| `ARRIVAL_RADIUS_M` | 150 | A fix this close to the next stop marks it arrived |
| `LATE_GRACE` | 10 min | ETA this far past the window's end raises a late alert |
| `LOST_SIGNAL` | 5 min | No fix for this long during a trip raises a lost-signal alert |
| `LATE_DEPARTURE` | 15 min | A planned trip not started this long after its time raises an alert |
| `MAX_ACCURACY_M` | 500 | Fixes less accurate than this are refused |

The phone sends a fix every 10 seconds or after moving 25 metres (`frontend/src/modules/fleet/DriverView.jsx`). The planner's time limit is 3 seconds (`PLAN_TIME_LIMIT_S` in `routes.py`).

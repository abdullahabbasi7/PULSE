"""Drives a demo van along its trip, so the live map can be shown without leaving the room.

Signs in as a driver through the API, starts the driver's next trip if none is in progress,
then sends a GPS position every 2 seconds while moving towards each stop (much faster than
a real van). PULSE marks each arrival by itself when the van comes within 150 m; the script
then waits a moment and marks the stop done, like a driver tapping "Done here".

    python -m scripts.simulate_drive
    python -m scripts.simulate_drive --api http://localhost:8000 --driver driver@royal-demo.pk --speed 600

Open Fleet & Routes → Live map as the owner or manager while it runs.
"""

import argparse
import math
import time
from datetime import datetime, timezone

import httpx

from scripts.seed_demo import PASSWORD


def step_towards(a, b, metres):
    """A point `metres` along the straight line from a to b (or b if closer)."""
    dlat = (b[0] - a[0]) * 111_320
    dlng = (b[1] - a[1]) * 111_320 * math.cos(math.radians(a[0]))
    dist = math.hypot(dlat, dlng)
    if dist <= metres:
        return b, dist
    f = metres / dist
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), dist


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--driver", default="driver@royal-demo.pk")
    parser.add_argument("--password", default=PASSWORD)
    parser.add_argument("--speed", type=float, default=400, help="metres moved per 2-second tick (default 400, about 720 km/h)")
    args = parser.parse_args()

    api = httpx.Client(base_url=f"{args.api.rstrip('/')}/api/v1", timeout=20)
    login = api.post("/auth/login", json={"identifier": args.driver, "password": args.password})
    login.raise_for_status()
    api.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    trips = api.get("/fleet/my/trips").json()
    trip = next((t for t in trips if t["status"] == "in_progress"), None)
    if trip is None:
        planned = [t for t in trips if t["status"] == "planned"]
        if not planned:
            print("This driver has no planned trip. Create one under Fleet & Routes → Trips.")
            return
        trip = api.post(f"/fleet/trips/{planned[0]['id']}/start").json()
        print(f"Started the trip in {trip['vehicle_name']}")

    here = (trip["start_place"]["lat"], trip["start_place"]["lng"])
    for stop in trip["stops"]:
        if stop["status"] in ("done", "skipped"):
            here = (stop["lat"], stop["lng"])
            continue
        target = (stop["lat"], stop["lng"])
        print(f"Driving to {stop['place_name']}…")
        arrived = stop["status"] == "arrived"
        while not arrived:
            here, left = step_towards(here, target, args.speed)
            r = api.post("/fleet/positions", json={"lat": here[0], "lng": here[1], "accuracy_m": 6, "speed_kmh": 35})
            if r.status_code >= 400:
                print(f"  server said: {r.json().get('detail')}")
                return
            msg = r.json()
            eta = (msg.get("next_stop") or {}).get("eta")
            mins = (datetime.fromisoformat(eta) - datetime.now(timezone.utc)).total_seconds() / 60 if eta else 0
            print(f"  {left:7.0f} m to go · PULSE expects arrival in {max(mins, 0):.0f} min at real driving speed")
            arrived = msg.get("arrived_stop_id") == stop["id"]
            time.sleep(2)
        print(f"  arrived at {stop['place_name']}; unloading…")
        time.sleep(6)
        api.post(f"/fleet/trips/{trip['id']}/stops/{stop['id']}/done").raise_for_status()
    print("Trip finished.")


if __name__ == "__main__":
    main()

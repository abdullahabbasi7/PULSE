"""M6 Fleet Telemetry & Route Optimisation (FR46.1-FR46.17)."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.modules.fleet.ai.eta import train
from app.modules.fleet.ai.evaluate import DEPOT, simulated_day
from app.modules.fleet.ai.planner import first_come_baseline, solve
from tests.test_bookings import _booking

KARACHI = ZoneInfo("Asia/Karachi")  # the default company time zone
API = "/api/v1/fleet"

# Real points in Islamabad, a few kilometres apart.
DEPOT_PT = (33.6844, 73.0479)  # F-8
VENUE_A = (33.7077, 73.0498)  # F-6
VENUE_B = (33.6518, 73.0682)  # I-8
VENUE_C = (33.7294, 73.0931)  # Bani Gala road


def _now_local() -> datetime:
    return datetime.now(timezone.utc).astimezone(KARACHI)


def _hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


@pytest.fixture
def fleet(client, new_company, member):
    """A company with a manager, a driver, a van, a depot and three venues."""
    owner, _ = new_company("Fleet Caterers")
    driver = member(owner, "driver")
    driver_id = client.get(f"{API}/drivers", headers=owner).json()[0]["id"]

    def place(name, pt, kind="venue"):
        r = client.post(f"{API}/places", headers=owner, json={"name": name, "kind": kind, "lat": pt[0], "lng": pt[1]})
        assert r.status_code == 201, r.text
        return r.json()

    van = client.post(f"{API}/vehicles", headers=owner, json={
        "name": "Van 1", "plate_number": "lea-1234", "kind": "van", "capacity_kg": 1200, "default_driver_id": driver_id})
    assert van.status_code == 201, van.text
    return {
        "owner": owner, "driver": driver, "driver_id": driver_id, "van": van.json(),
        "depot": place("Kitchen", DEPOT_PT, "depot"), "a": place("Marquee A", VENUE_A),
        "b": place("Hall B", VENUE_B), "c": place("Farmhouse C", VENUE_C),
    }


def _trip(client, f, stops, start=None, vehicle=None, driver_id=None):
    start = start or _now_local()
    body = {
        "vehicle_id": (vehicle or f["van"])["id"], "driver_id": driver_id or f["driver_id"],
        "start_place_id": f["depot"]["id"], "trip_date": start.date().isoformat(), "start_time": _hm(start),
        "stops": stops,
    }
    r = client.post(f"{API}/trips", headers=f["owner"], json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _ws_token(headers):
    return headers["Authorization"].split()[1]


# ---------------------------------------------------------------- fleet records

def test_vehicle_register_and_duplicate_plate(client, fleet):
    owner = fleet["owner"]
    assert fleet["van"]["plate_number"] == "LEA-1234" and fleet["van"]["default_driver_name"] == "Test Driver"
    dup = client.post(f"{API}/vehicles", headers=owner, json={"name": "Other", "plate_number": "LEA-1234"})
    assert dup.status_code == 409
    # A staff member cannot be a vehicle's driver; only users with the driver role.
    staff_id = client.get("/api/v1/users", headers=owner).json()[0]["id"]  # the owner
    assert client.patch(f"{API}/vehicles/{fleet['van']['id']}", headers=owner, json={"default_driver_id": staff_id}).status_code == 422

    off = client.patch(f"{API}/vehicles/{fleet['van']['id']}", headers=owner, json={"is_active": False})
    assert off.status_code == 200 and off.json()["is_active"] is False
    blocked = client.post(f"{API}/trips", headers=owner, json={
        "vehicle_id": fleet["van"]["id"], "driver_id": fleet["driver_id"], "start_place_id": fleet["depot"]["id"],
        "trip_date": _now_local().date().isoformat(), "start_time": "10:00", "stops": [{"place_id": fleet["a"]["id"]}]})
    assert blocked.status_code == 409


def test_places_validate_coordinates(client, fleet):
    owner = fleet["owner"]
    assert client.post(f"{API}/places", headers=owner, json={"name": "Nowhere", "lat": 95, "lng": 73}).status_code == 422
    assert client.post(f"{API}/places", headers=owner, json={"name": "Nowhere", "lat": 33, "lng": 181}).status_code == 422
    moved = client.patch(f"{API}/places/{fleet['a']['id']}", headers=owner, json={"address": "Street 1, F-6"})
    assert moved.status_code == 200 and moved.json()["address"] == "Street 1, F-6"
    names = [p["name"] for p in client.get(f"{API}/places", headers=owner).json()]
    assert names[0] == "Kitchen"  # depots first


# ---------------------------------------------------------------- trips

def test_trip_plan_times_and_window_warning(client, fleet):
    start = _now_local().replace(hour=10, minute=0) + timedelta(days=1)
    trip = _trip(client, fleet, [
        {"place_id": fleet["a"]["id"], "service_minutes": 30, "window_start": "10:00", "window_end": "12:00"},
        # Impossible: the window closes before the van can get there.
        {"place_id": fleet["b"]["id"], "service_minutes": 20, "window_start": "10:00", "window_end": "10:05"},
    ], start=start)
    a, b = trip["stops"]
    arr_a, arr_b = datetime.fromisoformat(a["planned_arrival"]), datetime.fromisoformat(b["planned_arrival"])
    assert start < arr_a < start + timedelta(minutes=40)  # F-8 to F-6 is a short drive
    assert arr_b > arr_a + timedelta(minutes=30)  # 30 min at stop A first
    assert not a["late"] and b["late"]
    assert len(trip["warnings"]) == 1 and "Hall B" in trip["warnings"][0]
    assert trip["planned_km"] > 5 and trip["planned_minutes"] > 50


def test_trip_lifecycle_and_driver_screen(client, fleet, new_company):
    owner, driver = fleet["owner"], fleet["driver"]
    booking = _booking(client, owner, event_date=_now_local().date().isoformat(), venue="Marquee A")
    client.post(f"/api/v1/bookings/{booking['id']}/status", headers=owner, json={"status": "quoted"})
    client.post(f"/api/v1/bookings/{booking['id']}/status", headers=owner, json={"status": "confirmed"})
    trip = _trip(client, fleet, [
        {"place_id": fleet["a"]["id"], "booking_id": booking["id"], "purpose": "deliver"},
        {"place_id": fleet["b"]["id"], "purpose": "pickup"},
    ])
    s1, s2 = trip["stops"]

    mine = client.get(f"{API}/my/trips", headers=driver).json()
    assert [t["id"] for t in mine] == [trip["id"]]
    assert mine[0]["next_stop_id"] == s1["id"] and "google.com/maps/dir" in mine[0]["directions_url"]
    assert s1["booking_label"] == "Sara Ahmed: wedding"

    # Nothing can be done at a stop before the trip starts.
    assert client.post(f"{API}/trips/{trip['id']}/stops/{s1['id']}/done", headers=driver).status_code == 409
    started = client.post(f"{API}/trips/{trip['id']}/start", headers=driver)
    assert started.status_code == 200 and started.json()["status"] == "in_progress"
    # The linked event now shows as dispatched on the M1 live board.
    assert client.get(f"/api/v1/bookings/{booking['id']}", headers=owner).json()["progress"] == "dispatched"

    assert client.post(f"{API}/trips/{trip['id']}/stops/{s1['id']}/arrive", headers=driver).json()["stops"][0]["status"] == "arrived"
    after = client.post(f"{API}/trips/{trip['id']}/stops/{s1['id']}/done", headers=driver).json()
    assert after["stops"][0]["status"] == "done" and after["next_stop_id"] == s2["id"]
    # Skipping needs a reason, and the last stop ends the trip.
    assert client.post(f"{API}/trips/{trip['id']}/stops/{s2['id']}/skip", headers=driver, json={"reason": ""}).status_code == 422
    done = client.post(f"{API}/trips/{trip['id']}/stops/{s2['id']}/skip", headers=driver, json={"reason": "Hall was closed"}).json()
    assert done["status"] == "completed" and done["ended_at"] and done["stops"][1]["note"] == "Skipped: Hall was closed"

    # A finished trip cannot be cancelled; a planned one can, with a reason.
    assert client.post(f"{API}/trips/{trip['id']}/cancel", headers=owner, json={"reason": "No longer needed"}).status_code == 409
    other = _trip(client, fleet, [{"place_id": fleet["c"]["id"]}])
    assert client.post(f"{API}/trips/{other['id']}/cancel", headers=driver, json={"reason": "No longer"}).status_code == 403
    cancelled = client.post(f"{API}/trips/{other['id']}/cancel", headers=owner, json={"reason": "Client postponed"}).json()
    assert cancelled["status"] == "cancelled" and cancelled["cancel_reason"] == "Client postponed"


def test_cannot_start_two_trips_with_one_vehicle(client, fleet, member):
    first = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    second = _trip(client, fleet, [{"place_id": fleet["b"]["id"]}])
    assert client.post(f"{API}/trips/{first['id']}/start", headers=fleet["driver"]).status_code == 200
    assert client.post(f"{API}/trips/{second['id']}/start", headers=fleet["owner"]).status_code == 409


def test_driver_sees_only_own_trips(client, fleet, member):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    other_driver = member(fleet["owner"], "driver")
    assert client.get(f"{API}/my/trips", headers=other_driver).json() == []
    assert client.get(f"{API}/trips/{trip['id']}", headers=other_driver).status_code == 404
    assert client.post(f"{API}/trips/{trip['id']}/start", headers=other_driver).status_code == 404
    # Drivers and staff cannot manage the fleet or see the live map.
    for headers in (other_driver, member(fleet["owner"], "staff")):
        assert client.get(f"{API}/live", headers=headers).status_code == 403
        assert client.get(f"{API}/vehicles", headers=headers).status_code == 403


# ---------------------------------------------------------------- positions

def test_driver_position_needs_trip_in_progress(client, fleet):
    fix = {"lat": DEPOT_PT[0], "lng": DEPOT_PT[1], "accuracy_m": 10}
    assert client.post(f"{API}/positions", headers=fleet["driver"], json=fix).status_code == 409
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    r = client.post(f"{API}/positions", headers=fleet["driver"], json=fix)
    assert r.status_code == 201, r.text
    assert r.json()["next_stop"]["place_name"] == "Marquee A" and r.json()["next_stop"]["eta"]


def test_bad_positions_refused(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    future = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    for fix in ({"lat": 91, "lng": 73}, {"lat": 0, "lng": 0}, {"lat": 33.7, "lng": 73.0, "accuracy_m": 900},
                {"lat": 33.7, "lng": 73.0, "recorded_at": future}):
        assert client.post(f"{API}/positions", headers=fleet["driver"], json=fix).status_code == 422, fix


def test_auto_arrival_inside_geofence(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}, {"place_id": fleet["b"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    far = client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": 33.695, "lng": 73.049}).json()
    assert far["arrived_stop_id"] is None
    near = client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": VENUE_A[0] + 0.0008, "lng": VENUE_A[1]}).json()
    assert near["arrived_stop_id"] == trip["stops"][0]["id"]  # about 90 m away
    assert client.get(f"{API}/trips/{trip['id']}", headers=fleet["owner"]).json()["stops"][0]["status"] == "arrived"


def test_gps_tracker_endpoint(client, fleet):
    owner, van = fleet["owner"], fleet["van"]
    key = client.post(f"{API}/vehicles/{van['id']}/tracker-key", headers=owner).json()
    assert key["tracker_key"].startswith("trk_") and key["url_path"].endswith(key["tracker_key"])
    ts = int(datetime.now(timezone.utc).timestamp())
    ok = client.get(f"{API}/tracker", params={"id": key["tracker_key"], "lat": 33.69, "lon": 73.05, "timestamp": ts, "speed": 10})
    assert ok.status_code == 200 and ok.text == "OK"
    live = client.get(f"{API}/live", headers=owner).json()
    pos = next(v for v in live["vehicles"] if v["vehicle_id"] == van["id"])["position"]
    assert pos["source"] == "tracker" and pos["speed_kmh"] == 18.5  # 10 knots
    # POST form (Traccar Client), unknown key, and a regenerated key that replaces the old one.
    assert client.post(f"{API}/tracker", data={"id": key["tracker_key"], "lat": "33.70", "lon": "73.06"}).status_code == 200
    assert client.get(f"{API}/tracker", params={"id": "trk_wrong", "lat": 33.69, "lon": 73.05}).status_code == 401
    client.post(f"{API}/vehicles/{van['id']}/tracker-key", headers=owner)
    assert client.get(f"{API}/tracker", params={"id": key["tracker_key"], "lat": 33.69, "lon": 73.05}).status_code == 401


# ---------------------------------------------------------------- live map

def test_live_snapshot(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"], "window_end": "23:59"}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": DEPOT_PT[0], "lng": DEPOT_PT[1], "speed_kmh": 25})
    live = client.get(f"{API}/live", headers=fleet["owner"]).json()
    v = live["vehicles"][0]
    assert v["trip_status"] == "in_progress" and v["driver_name"] == "Test Driver"
    assert v["position"]["speed_kmh"] == 25 and v["seconds_since_fix"] < 60
    eta = datetime.fromisoformat(v["next_stop"]["eta"])
    assert datetime.now(timezone.utc) < eta < datetime.now(timezone.utc) + timedelta(minutes=40)
    assert {p["name"] for p in live["places"]} >= {"Kitchen", "Marquee A"}
    assert live["alerts"] == []


def test_live_websocket_receives_positions(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    with client.websocket_connect(f"{API}/ws/live?token={_ws_token(fleet['owner'])}") as live:
        assert live.receive_json()["type"] == "hello"
        client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": 33.69, "lng": 73.05})
        msg = live.receive_json()
        assert msg["type"] == "position" and msg["vehicle_id"] == fleet["van"]["id"] and msg["position"]["lat"] == 33.69
    # Drivers and bad tokens cannot open the live map.
    for token in (_ws_token(fleet["driver"]), "nonsense"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"{API}/ws/live?token={token}") as ws:
                ws.receive_json()


def test_driver_websocket_stream(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    with client.websocket_connect(f"{API}/ws/driver?token={_ws_token(fleet['driver'])}") as phone:
        phone.send_json({"lat": 33.69, "lng": 73.05})
        assert phone.receive_json()["type"] == "error"  # trip not started yet
        client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
        with client.websocket_connect(f"{API}/ws/live?token={_ws_token(fleet['owner'])}") as live:
            live.receive_json()
            phone.send_json({"lat": 33.69, "lng": 73.05, "accuracy_m": 8})
            ack = phone.receive_json()
            assert ack["type"] == "ack" and ack["next_stop"]["place_name"] == "Marquee A"
            assert live.receive_json()["position"]["source"] == "phone"
            phone.send_json({"lat": "north"})
            assert phone.receive_json()["detail"] == "Invalid position."


def test_trip_replay(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    for lat in (33.6844, 33.6900, 33.6960, 33.7020):
        client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": lat, "lng": 73.0480})
    r = client.get(f"{API}/trips/{trip['id']}/replay", headers=fleet["owner"]).json()
    assert len(r["path"]) == 4 and 1.9 < r["driven_km"] < 2.1


# ---------------------------------------------------------------- alerts and AI

def test_late_alerts(client, fleet, member):
    now = _now_local()
    # A trip that should have left 30 minutes ago.
    _trip(client, fleet, [{"place_id": fleet["a"]["id"]}], start=now - timedelta(minutes=30))
    kinds = {a["kind"] for a in client.get(f"{API}/alerts", headers=fleet["owner"]).json()}
    assert "late_departure" in kinds

    # A trip under way that cannot make its window (it closed an hour ago).
    van2 = client.post(f"{API}/vehicles", headers=fleet["owner"], json={"name": "Van 2", "plate_number": "RIK-77"}).json()
    driver2 = member(fleet["owner"], "driver")
    d2 = [d for d in client.get(f"{API}/drivers", headers=fleet["owner"]).json() if d["id"] != fleet["driver_id"]][0]["id"]
    late = _trip(client, fleet, [{"place_id": fleet["c"]["id"], "window_end": _hm(now - timedelta(hours=1))}],
                 start=now - timedelta(minutes=5), vehicle=van2, driver_id=d2)
    client.post(f"{API}/trips/{late['id']}/start", headers=driver2)
    client.post(f"{API}/positions", headers=driver2, json={"lat": DEPOT_PT[0], "lng": DEPOT_PT[1]})
    alerts = client.get(f"{API}/alerts", headers=fleet["owner"]).json()
    arrival = [a for a in alerts if a["kind"] == "late_arrival"]
    assert arrival and arrival[0]["trip_id"] == late["id"] and "Farmhouse C" in arrival[0]["message"]


def test_lost_signal_alert(client, fleet):
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    client.post(f"{API}/trips/{trip['id']}/start", headers=fleet["driver"])
    eight_min_ago = (datetime.now(timezone.utc) - timedelta(minutes=8)).isoformat()
    client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": 33.69, "lng": 73.05, "recorded_at": eight_min_ago})
    lost = [a for a in client.get(f"{API}/alerts", headers=fleet["owner"]).json() if a["kind"] == "lost_signal"]
    assert lost and "8 min" in lost[0]["message"]
    client.post(f"{API}/positions", headers=fleet["driver"], json={"lat": 33.69, "lng": 73.05})
    assert not [a for a in client.get(f"{API}/alerts", headers=fleet["owner"]).json() if a["kind"] == "lost_signal"]


def test_eta_model_beats_fixed_speed():
    m = train(n_train=5000, n_test=1500).metrics
    assert m["model_mae_min"] < m["baseline_mae_min"] / 2
    assert m["model_within_15pct"] > 70


def test_route_planner_beats_baseline():
    import random

    eta = train(n_train=5000, n_test=500)
    leave = datetime(2026, 12, 12, 13, 0)
    fn = lambda kms: list(eta.minutes_many(kms, leave))  # noqa: E731
    rng = random.Random(7)
    opt_total = base_total = 0
    for _ in range(5):
        vehicles, stops = simulated_day(rng)
        opt = solve(DEPOT, vehicles, stops, fn, time_limit_s=0.5)
        base = first_come_baseline(DEPOT, vehicles, stops, fn)
        assert opt.late_stops == 0
        assert len(opt.unassigned) + sum(len(r.stops) for r in opt.routes) == len(stops)
        for route, veh in zip(opt.routes, vehicles):
            assert route.load_kg <= veh.capacity_kg
            for s in route.stops:  # every stop inside its window
                stop = next(p for p in stops if p.key == s.key)
                assert stop.window_start <= s.arrival <= stop.window_end
        opt_total += opt.drive_minutes
        base_total += base.drive_minutes
    assert opt_total < base_total


def test_plan_then_approve_creates_trips(client, fleet):
    owner = fleet["owner"]
    van2 = client.post(f"{API}/vehicles", headers=owner, json={"name": "Van 2", "plate_number": "RIK-78", "capacity_kg": 800}).json()
    day = (_now_local() + timedelta(days=1)).date().isoformat()
    stops = [
        {"place_id": fleet["a"]["id"], "window_start": "13:00", "window_end": "15:00", "service_minutes": 30, "load_kg": 300},
        {"place_id": fleet["b"]["id"], "window_start": "13:00", "window_end": "16:00", "service_minutes": 20, "load_kg": 400},
        {"place_id": fleet["c"]["id"], "window_start": "14:00", "window_end": "17:00", "service_minutes": 30, "load_kg": 200},
    ]
    r = client.post(f"{API}/plan", headers=owner, json={
        "trip_date": day, "start_time": "12:30", "depot_place_id": fleet["depot"]["id"],
        "vehicle_ids": [fleet["van"]["id"], van2["id"]], "stops": stops})
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["unassigned"] == [] and plan["optimised"]["stops_late"] == 0
    assert plan["optimised"]["drive_minutes"] <= plan["baseline"]["drive_minutes"]
    assert sorted(s["index"] for route in plan["routes"] for s in route["stops"]) == [0, 1, 2]
    # Proposing changes nothing.
    assert client.get(f"{API}/trips", headers=owner, params={"day": day}).json() == []

    approved = [
        {"vehicle_id": route["vehicle_id"], "driver_id": fleet["driver_id"], "start_place_id": fleet["depot"]["id"],
         "trip_date": day, "start_time": "12:30", "stops": [stops[s["index"]] for s in route["stops"]]}
        for route in plan["routes"] if route["stops"]
    ]
    created = client.post(f"{API}/plan/approve", headers=owner, json=approved)
    assert created.status_code == 201, created.text
    assert all(t["from_plan"] for t in created.json())
    assert len(client.get(f"{API}/trips", headers=owner, params={"day": day}).json()) == len(approved)

    hints = client.get(f"{API}/bookings-for-day", headers=owner, params={"day": day}).json()
    assert hints == []  # no confirmed events that day


def test_fleet_is_private_to_each_company(client, fleet, new_company):
    other, _ = new_company("Other Caterers")
    trip = _trip(client, fleet, [{"place_id": fleet["a"]["id"]}])
    assert client.get(f"{API}/vehicles", headers=other).json() == []
    assert client.get(f"{API}/places", headers=other).json() == []
    assert client.get(f"{API}/trips/{trip['id']}", headers=other).status_code == 404
    assert client.get(f"{API}/live", headers=other).json()["vehicles"] == []
    # The other company cannot put our van or places on its own trip.
    r = client.post(f"{API}/plan", headers=other, json={
        "trip_date": "2027-01-01", "start_time": "10:00", "depot_place_id": fleet["depot"]["id"],
        "vehicle_ids": [fleet["van"]["id"]], "stops": [{"place_id": fleet["a"]["id"]}]})
    assert r.status_code == 404
    # The same plate can be registered by a different company.
    assert client.post(f"{API}/vehicles", headers=other, json={"name": "V", "plate_number": "LEA-1234"}).status_code == 201


def test_map_tiles_fall_back_to_the_next_provider_and_check_tile_numbers(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException

    from app.modules.fleet import tiles

    monkeypatch.setattr(tiles, "CACHE_DIR", tmp_path)
    monkeypatch.setenv("FLEET_TILE_UPSTREAMS", "https://down.example/{z}/{x}/{y}.png,https://up.example/{z}/{x}/{y}.png")
    calls = []

    def fake(url):
        calls.append(url)
        if "down" in url:
            raise OSError("403")
        return b"\x89PNG tile", "image/png"

    assert tiles.get_tile(12, 2880, 1645, fetcher=fake) == (b"\x89PNG tile", "image/png")
    assert calls == ["https://down.example/12/2880/1645.png", "https://up.example/12/2880/1645.png"]
    assert tiles.get_tile(12, 2880, 1645, fetcher=fake)[0] == b"\x89PNG tile" and len(calls) == 2  # from the cache
    with pytest.raises(HTTPException):
        tiles.get_tile(3, 99, 1, fetcher=fake)


def test_place_search_reads_nominatim_and_falls_back_to_photon():
    from app.modules.fleet import geocode

    def nominatim(path, params):
        assert path == "search" and params["q"] == "f-7 markaz test"
        return [{"name": "F-7 Markaz", "display_name": "F-7 Markaz, Islamabad, Pakistan", "lat": "33.7205", "lon": "73.0560"}]

    found = geocode.search("f-7 markaz test", (33.66, 73.05), get=nominatim)
    assert found[0].name == "F-7 Markaz" and abs(found[0].lng - 73.056) < 1e-6

    def photon_only(path, params):
        if path == "search":
            raise OSError("nominatim down")
        return {"features": [{"geometry": {"coordinates": [73.1, 33.6]}, "properties": {"name": "Pearl Hall", "city": "Rawalpindi"}}]}

    found = geocode.search("pearl hall fallback test", None, get=photon_only)
    assert found[0].name == "Pearl Hall" and found[0].address == "Pearl Hall, Rawalpindi" and found[0].lat == 33.6


def test_planner_explains_why_a_stop_was_not_fitted():
    from app.modules.fleet.ai.planner import PlanStop, PlanVehicle, why_unassigned

    minutes = lambda kms: [k * 2.5 for k in kms]  # noqa: E731
    depot, fleet = (33.66, 73.05), [PlanVehicle("truck", 2000), PlanVehicle("pickup", 700)]
    assert why_unassigned(depot, fleet, PlanStop("0", 33.6, 73.1, None, None, 20, 10000), minutes) == ("capacity", 2000)
    assert why_unassigned(depot, fleet, PlanStop("0", 33.6, 73.1, None, -370, 20, 100), minutes)[0] == "too_early"
    assert why_unassigned(depot, fleet, PlanStop("0", 33.6, 73.1, None, 100, 20, 100), minutes) == ("combination", 0)

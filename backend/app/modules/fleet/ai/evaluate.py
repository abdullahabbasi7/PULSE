"""Compares the OR-Tools route planner with the first-come baseline on simulated days.

    python -m app.modules.fleet.ai.evaluate [days]

Each simulated day has a depot in Islamabad, 2 to 4 vans and 8 to 18 deliveries spread over
the twin cities, with arrival windows across the afternoon and evening, set-up times and
loads, as a caterer with several events on a busy wedding-season day would have. Both
methods use the same driving-time model. Results are written to stdout as Markdown.
"""

from __future__ import annotations

import random
import statistics
import sys
import time
from datetime import datetime

from app.modules.fleet.ai.eta import train
from app.modules.fleet.ai.planner import PlanStop, PlanVehicle, first_come_baseline, solve

DEPOT = (33.6844, 73.0479)  # Islamabad (F-8 area)


def simulated_day(rng: random.Random) -> tuple[list[PlanVehicle], list[PlanStop]]:
    vehicles = [PlanVehicle(f"van{i}", capacity_kg=rng.choice([800, 1200, 1500])) for i in range(rng.randint(2, 4))]
    stops = []
    for i in range(rng.randint(8, 18)):
        lat = DEPOT[0] + rng.uniform(-0.15, 0.12)  # Rawalpindi to Bahria Town to Bani Gala
        lng = DEPOT[1] + rng.uniform(-0.12, 0.20)
        start = rng.randrange(30, 360, 15)  # windows open between 30 min and 6 h after the vans leave
        width = rng.choice([45, 60, 90, 120])
        stops.append(PlanStop(f"s{i}", lat, lng, start, start + width, rng.choice([15, 20, 30, 45]), rng.randint(50, 400)))
    return vehicles, stops


def main(days: int = 100) -> None:
    eta = train()
    leave = datetime(2026, 12, 12, 13, 0)  # a Saturday afternoon in wedding season
    rng = random.Random(2026)
    rows = []
    for _ in range(days):
        vehicles, stops = simulated_day(rng)
        fn = lambda kms: list(eta.minutes_many(kms, leave))  # noqa: E731
        t0 = time.time()
        opt = solve(DEPOT, vehicles, stops, fn, time_limit_s=1.0)
        secs = time.time() - t0
        base = first_come_baseline(DEPOT, vehicles, stops, fn)
        n = len(stops)
        rows.append({
            "stops": n,
            "opt_drive": opt.drive_minutes, "base_drive": base.drive_minutes,
            "opt_on_time": opt.on_time_stops / n * 100, "base_on_time": base.on_time_stops / n * 100,
            "opt_unassigned": len(opt.unassigned), "base_late": base.late_stops, "secs": secs,
        })

    def mean(key: str) -> float:
        return statistics.mean(r[key] for r in rows)

    saving = (1 - mean("opt_drive") / mean("base_drive")) * 100
    print(f"Simulated days: {days}; stops per day: {min(r['stops'] for r in rows)}-{max(r['stops'] for r in rows)}\n")
    print("| Measure | OR-Tools planner | First-come baseline |")
    print("|---|---|---|")
    print(f"| Driving minutes per day (mean) | {mean('opt_drive'):.0f} | {mean('base_drive'):.0f} |")
    print(f"| Stops reached inside their window | {mean('opt_on_time'):.1f}% | {mean('base_on_time'):.1f}% |")
    print(f"| Stops late (mean per day) | 0 | {mean('base_late'):.2f} |")
    print(f"| Stops it could not fit (mean per day) | {mean('opt_unassigned'):.2f} | 0 |")
    print(f"| Solve time (mean, 1 s limit) | {mean('secs'):.2f} s | under 0.01 s |")
    print(f"\nDriving time saved by the planner: {saving:.1f}%")
    print(f"ETA model on held-out trips: {eta.metrics}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)

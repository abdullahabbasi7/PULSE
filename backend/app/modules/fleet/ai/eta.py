"""Travel-time (ETA) model (Module 6 AI).

Estimates how many minutes a vehicle needs to drive between two points, from the
straight-line distance, the time of day and the day of the week. PULSE does not call a
paid road-routing service, so the model has to learn two things at once: how much longer
the road is than the straight line, and how fast traffic moves at that hour.

Model: gradient-boosted regression trees on log(minutes), so errors are relative.
Baseline: what a dispatcher does by hand, "road distance is about 1.3 times the straight
line, and a van averages 30 km/h in town".

Training data comes from a trip simulator for South Asian cities: short trips wind through
streets (larger detour, lower speed), long trips use highways, traffic peaks in the morning
and evening rush, around Friday prayers and on wedding-season evenings, and every trip has
random delay. Completed PULSE trips, whose real start and arrival times are recorded, can be
added to the training set as a company's history grows.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

MODEL_VERSION = 1
MODEL_FILE = "fleet_eta.joblib"

BASELINE_DETOUR = 1.3
BASELINE_SPEED_KMH = 30.0


def baseline_minutes(km: float) -> float:
    return km * BASELINE_DETOUR / BASELINE_SPEED_KMH * 60


# ---------------------------------------------------------------- simulator

def _congestion(hour: float, weekday: int) -> float:
    """How much slower than free flow traffic is at this local hour (1.0 = free flow)."""
    weekend = weekday == 6  # Sunday is the weekly holiday in Pakistan
    morning = 0.0 if weekend else 0.65 * math.exp(-((hour - 8.6) ** 2) / 0.9)
    evening = (0.45 if weekend else 0.85) * math.exp(-((hour - 18.0) ** 2) / 2.0)
    midday = 0.25 * math.exp(-((hour - 13.5) ** 2) / 1.5)
    prayers = 0.35 * math.exp(-((hour - 13.3) ** 2) / 0.6) if weekday == 4 else 0.0  # Friday
    wedding = 0.3 * math.exp(-((hour - 20.5) ** 2) / 2.5)  # baraat traffic in the evening
    night = -0.2 if hour < 6 or hour >= 23 else 0.0
    return max(0.75, 1.0 + morning + evening + midday + prayers + wedding + night)


def simulate_minutes(km: float, hour: float, weekday: int, rng: random.Random | None = None) -> float:
    """Driving minutes for a trip of `km` straight-line kilometres starting at `hour`."""
    rng = rng or random
    detour = 1.22 + 0.45 * math.exp(-km / 3.0)
    detour *= math.exp(rng.gauss(0, 0.08))
    road_km = km * detour
    free_speed = 20 + 42 * (1 - math.exp(-road_km / 14))  # streets for short trips, highways for long ones
    minutes = road_km / free_speed * 60 * _congestion(hour, weekday)
    minutes += 2.5 + rng.expovariate(1 / 1.5)  # signals, parking, gates
    return minutes * math.exp(rng.gauss(0, 0.10))


def simulate_trips(n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = random.Random(seed)
    rows, ys = [], []
    for _ in range(n):
        km = math.exp(rng.uniform(math.log(0.3), math.log(60)))
        hour = rng.uniform(0, 24)
        weekday = rng.randrange(7)
        rows.append(features(km, hour, weekday))
        ys.append(simulate_minutes(km, hour, weekday, rng))
    return np.array(rows), np.array(ys)


# ---------------------------------------------------------------- model

def features(km: float, hour: float, weekday: int) -> list[float]:
    angle = 2 * math.pi * hour / 24
    return [km, math.log1p(km), hour, math.sin(angle), math.cos(angle), weekday,
            float(weekday == 4), float(weekday == 6)]


@dataclass
class EtaModel:
    model: HistGradientBoostingRegressor
    metrics: dict
    version: int = MODEL_VERSION

    def minutes(self, km: float, when: datetime) -> float:
        """Driving minutes for `km` straight-line kilometres, leaving at local time `when`."""
        return float(self.minutes_many([km], when)[0])

    def minutes_many(self, kms: list[float], when: datetime) -> np.ndarray:
        if not kms:
            return np.zeros(0)
        hour = when.hour + when.minute / 60
        x = np.array([features(k, hour, when.weekday()) for k in kms])
        pred = np.expm1(self.model.predict(x))
        # Standing still takes no time; very short hops still take a minute or two.
        return np.where(np.array(kms) < 0.02, 0.0, np.maximum(pred, 1.0))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: Path) -> EtaModel | None:
        try:
            model = joblib.load(path)
        except Exception:
            return None
        return model if getattr(model, "version", None) == MODEL_VERSION else None


def evaluate(model: HistGradientBoostingRegressor, x: np.ndarray, y: np.ndarray) -> dict:
    pred = np.expm1(model.predict(x))
    base = np.array([baseline_minutes(row[0]) for row in x])
    mae, base_mae = float(np.mean(np.abs(pred - y))), float(np.mean(np.abs(base - y)))
    mape = float(np.mean(np.abs(pred - y) / y)) * 100
    base_mape = float(np.mean(np.abs(base - y) / y)) * 100
    within = float(np.mean(np.abs(pred - y) <= np.maximum(3, 0.15 * y))) * 100
    base_within = float(np.mean(np.abs(base - y) <= np.maximum(3, 0.15 * y))) * 100
    return {
        "test_trips": int(len(y)),
        "model_mae_min": round(mae, 2), "baseline_mae_min": round(base_mae, 2),
        "model_mape_pct": round(mape, 1), "baseline_mape_pct": round(base_mape, 1),
        "model_within_15pct": round(within, 1), "baseline_within_15pct": round(base_within, 1),
    }


def train(n_train: int = 20000, n_test: int = 4000) -> EtaModel:
    started = time.time()
    x, y = simulate_trips(n_train, seed=6)
    model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, random_state=6)
    model.fit(x, np.log1p(y))
    x_test, y_test = simulate_trips(n_test, seed=66)  # held out: a different random stream
    metrics = evaluate(model, x_test, y_test) | {"train_trips": n_train, "train_seconds": round(time.time() - started, 1)}
    return EtaModel(model=model, metrics=metrics)


def train_and_save(path: Path) -> EtaModel:
    model = train()
    model.save(path)
    print(f"[ai] trained fleet ETA model: {model.metrics}")
    return model


if __name__ == "__main__":
    print(train().metrics)

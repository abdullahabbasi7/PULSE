"""M5 anomaly detection: an Isolation Forest over currency-free features.

Every feature compares an entry with the same company's own earlier entries, so the
model never sees a raw amount. A fuel claim of 9,000 rupees in Lahore and one of 120
dirhams in Dubai look the same to it if each is normal for its company. That lets one
model, trained on simulated ledgers, score any company in any currency.

Features (all >= 0, larger = more unusual):
    kind_z     robust z-score of log(amount) against the company's entries of the same type
    party_z    the same, against entries of this type for the same person or supplier
    guest_z    the same for cost per guest, for event expenses
    duplicate  1 if the same type, party and amount was recorded within 7 days (for wages and
               salaries, which repeat exactly: on the same day or for the same event)
    event_gap  log(1 + days the entry was recorded after its event)
    odd_hour   1 if recorded between midnight and 6 am (company time)
    no_receipt 1 if an above-usual expense has no receipt photo
    overpaid   how far client payments exceed the quoted amount (0.2 = 20% over)

Run `python -m app.modules.finance.ai.anomaly` to train, evaluate and save the model.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

MODEL_FILE = "finance_anomaly.joblib"
FEATURES = ("kind_z", "party_z", "guest_z", "duplicate", "event_gap", "odd_hour", "no_receipt", "overpaid")
EXPENSE_KINDS = ("supplier_bill", "fuel", "petty_cash", "other_expense")
PER_GUEST_KINDS = ("supplier_bill", "fuel", "petty_cash", "wage")
RECURRING = ("wage", "salary")
MIN_KIND_HISTORY = 5
MIN_PARTY_HISTORY = 3
Z_CLIP = 10.0
MIN_SPREAD = 0.15  # in log units (about 15%), so a run of identical amounts does not make every change look extreme

LABELS = {
    "client_payment": "client payment", "client_refund": "client refund", "supplier_bill": "supplier bill",
    "wage": "wage", "salary": "salary", "staff_advance": "staff advance", "fuel": "fuel claim",
    "petty_cash": "petty cash entry", "other_income": "income entry", "other_expense": "expense",
}


@dataclass
class Rec:
    """One ledger entry as the detector sees it."""

    kind: str
    amount: float
    entry_date: date
    party: str | None = None
    guests: int | None = None
    event_date: date | None = None
    hour: int = 12
    has_receipt: bool = True
    overpaid: float = 0.0
    booking: str | None = None  # event the entry belongs to
    party_label: str | None = None  # display name for reasons
    label: int = 0  # simulation only: 1 = injected anomaly
    tag: str = ""


@dataclass
class Scored:
    score: float
    flagged: bool
    reasons: list[str] = field(default_factory=list)
    features: dict[str, float] = field(default_factory=dict)


def _robust_z(x: float, values: list[float], minimum: int) -> tuple[float, float | None]:
    """(positive z-score, median) of x against values, or (0, None) with too little history."""
    if len(values) < minimum:
        return 0.0, None
    arr = np.asarray(values)
    med = float(np.median(arr))
    spread = max(float(np.median(np.abs(arr - med))) * 1.4826, MIN_SPREAD)
    return float(min(max((x - med) / spread, 0.0), Z_CLIP)), med


def features(rec: Rec, same_kind: list[Rec], same_party: list[Rec]) -> tuple[np.ndarray, dict]:
    """Feature vector for `rec` given the company's other entries of the same type
    (`same_kind`) and of the same type and party (`same_party`)."""
    log_amount = math.log(rec.amount)
    kind_z, kind_med = _robust_z(log_amount, [math.log(r.amount) for r in same_kind], MIN_KIND_HISTORY)
    party_z, party_med = (0.0, None)
    if rec.party:
        party_z, party_med = _robust_z(log_amount, [math.log(r.amount) for r in same_party], MIN_PARTY_HISTORY)

    guest_z, guest_med = 0.0, None
    if rec.kind in PER_GUEST_KINDS and rec.guests:
        per_guest = [math.log(r.amount / r.guests) for r in same_kind if r.guests]
        guest_z, guest_med = _robust_z(math.log(rec.amount / rec.guests), per_guest, MIN_KIND_HISTORY)

    duplicate_of = None
    if rec.party:
        for r in same_party:
            if abs(r.amount - rec.amount) >= 0.01:  # exact repeat (to the cent)
                continue
            if rec.kind in RECURRING:
                # A fixed daily wage or salary repeats exactly; only the same day or event is a duplicate.
                # With both linked to events, only the same event counts (one person can work two events a day).
                same = r.booking == rec.booking if rec.booking and r.booking else r.entry_date == rec.entry_date
            else:
                same = abs((r.entry_date - rec.entry_date).days) <= 7
            if same:
                duplicate_of = r
                break

    # Days recorded after the event: costs and final payments come within days of it.
    gap_days = max(0, (rec.entry_date - rec.event_date).days) if rec.event_date else 0
    usual = math.exp(kind_med) if kind_med is not None else None
    no_receipt = float(rec.kind in EXPENSE_KINDS and not rec.has_receipt and usual is not None and rec.amount > 1.5 * usual)

    vec = np.array([
        kind_z, party_z, guest_z, float(duplicate_of is not None), math.log1p(gap_days),
        float(rec.hour < 6), no_receipt, min(max(rec.overpaid, 0.0), 5.0),
    ])
    info = {
        "kind_ratio": rec.amount / usual if usual else None,
        "party_ratio": rec.amount / math.exp(party_med) if party_med is not None else None,
        "guest_ratio": (rec.amount / rec.guests) / math.exp(guest_med) if guest_med is not None else None,
        "duplicate_date": duplicate_of.entry_date if duplicate_of else None,
        "gap_days": gap_days,
    }
    return vec, info


def explain(rec: Rec, vec: np.ndarray, info: dict) -> list[str]:
    """Plain reasons for the accounts team."""
    f = dict(zip(FEATURES, vec))
    label = LABELS.get(rec.kind, "entry")
    reasons = []
    if f["kind_z"] >= 3 and info["kind_ratio"]:
        reasons.append(f"This {label} is {info['kind_ratio']:.1f} times the company's usual {label}.")
    if f["party_z"] >= 3 and info["party_ratio"] and (info["kind_ratio"] is None or f["kind_z"] < 3):
        who = rec.party_label or "this person or supplier"
        reasons.append(f"It is {info['party_ratio']:.1f} times what is usually recorded for {who}.")
    if f["guest_z"] >= 3 and info["guest_ratio"]:
        reasons.append(f"Cost per guest is {info['guest_ratio']:.1f} times usual for this type of entry.")
    if f["duplicate"]:
        reasons.append(f"Same amount and party as an entry on {info['duplicate_date']:%d %b %Y}: possible duplicate.")
    if info["gap_days"] > LATE_DAYS:
        reasons.append(f"Dated {info['gap_days']} days after its event.")
    if f["odd_hour"]:
        reasons.append(f"Recorded at {rec.hour}:00 at night.")
    if f["no_receipt"]:
        reasons.append("No receipt attached for an above-usual expense.")
    if f["overpaid"] > 0.01:
        reasons.append(f"The client has now paid {f['overpaid'] * 100:.0f}% more than the quoted amount.")
    return reasons


LATE_DAYS = 21


def rule_hits(X: np.ndarray) -> np.ndarray:
    """Cases flagged by rule whatever the score: a likely duplicate, an entry recorded more
    than three weeks after its event, or a client paying over 5% above the quote. The forest
    scores an entry by how few splits isolate it, so one extreme feature on its own scores
    only about as high as several mildly unusual ones; these rules cover the single-feature
    cases that are clear enough to always deserve a look."""
    X = np.atleast_2d(X)
    return (X[:, 3] > 0) | (X[:, 4] > math.log1p(LATE_DAYS)) | (X[:, 7] > 0.05)


def is_certain(vec: np.ndarray) -> bool:
    return bool(rule_hits(vec)[0])


class AnomalyDetector:
    def __init__(self, forest: IsolationForest, threshold: float, metrics: dict):
        self.forest = forest
        self.threshold = threshold
        self.metrics = metrics

    def score(self, rec: Rec, same_kind: list[Rec], same_party: list[Rec]) -> Scored:
        vec, info = features(rec, same_kind, same_party)
        score = float(-self.forest.score_samples(vec.reshape(1, -1))[0])
        reasons = explain(rec, vec, info)
        flagged = score >= self.threshold or is_certain(vec)
        if flagged and not reasons:
            reasons = ["Unusual mix of amount, timing and party compared with this company's past entries."]
        return Scored(round(score, 4), flagged, reasons if flagged else [], dict(zip(FEATURES, map(float, vec))))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"forest": self.forest, "threshold": self.threshold, "metrics": self.metrics}, path)

    @classmethod
    def load(cls, path: Path) -> AnomalyDetector | None:
        if not path.exists():
            return None
        try:
            data = joblib.load(path)
            return cls(data["forest"], data["threshold"], data["metrics"])
        except Exception:
            return None


# ---------------------------------------------------------------- simulation

# Typical amount of each type in "base units" (scaled per company to its currency).
BASE = {"client_payment": 400_000, "supplier_bill": 120, "fuel": 6_000, "petty_cash": 2_500,
        "wage": 2_500, "salary": 60_000, "staff_advance": 10_000, "other_expense": 8_000}


def simulate_company(rng: random.Random, n_events: int = 40, anomaly_rate: float = 0.03) -> list[Rec]:
    """A year of one company's ledger, in date order, with a few injected anomalies."""
    scale = math.exp(rng.uniform(math.log(0.003), math.log(3)))  # any currency
    staff = [f"staff{i}" for i in range(rng.randint(8, 25))]
    wage_of = {s: BASE["wage"] * scale * math.exp(rng.gauss(0, 0.25)) for s in staff}
    salary_of = {s: BASE["salary"] * scale * math.exp(rng.gauss(0, 0.3)) for s in staff[:4]}
    suppliers = [f"supplier{i}" for i in range(rng.randint(4, 10))]
    supplier_rate = {s: math.exp(rng.gauss(0, 0.3)) for s in suppliers}
    drivers = staff[: max(2, len(staff) // 5)]
    start = date(2026, 1, 1)
    recs: list[Rec] = []

    def hour() -> int:
        return rng.randint(6, 23) if rng.random() > 0.01 else rng.randint(0, 5)

    for event_no in range(n_events):
        booking = f"event{event_no}"
        event_day = start + timedelta(days=rng.randint(0, 360))
        guests = int(math.exp(rng.uniform(math.log(40), math.log(1200))))
        quote = BASE["client_payment"] * scale * guests / 300 * math.exp(rng.gauss(0, 0.2))
        advance = quote * rng.uniform(0.2, 0.5)
        recs.append(Rec("client_payment", advance, event_day - timedelta(days=rng.randint(10, 60)), "client", guests, event_day, hour()))
        if rng.random() < 0.85:
            recs.append(Rec("client_payment", quote - advance, event_day + timedelta(days=rng.randint(0, 10)), "client", guests, event_day, hour()))
        for s in rng.sample(suppliers, rng.randint(1, 3)):
            amount = BASE["supplier_bill"] * scale * guests * supplier_rate[s] * math.exp(rng.gauss(0, 0.2))
            recs.append(Rec("supplier_bill", amount, event_day - timedelta(days=rng.randint(0, 3)), s, guests, event_day, hour(), rng.random() > 0.1))
        for d in rng.sample(drivers, min(len(drivers), rng.randint(1, 2))):
            amount = BASE["fuel"] * scale * math.exp(rng.gauss(0, 0.3)) * (1 + guests / 2000)
            recs.append(Rec("fuel", amount, event_day + timedelta(days=rng.randint(0, 2)), d, guests, event_day, hour(), rng.random() > 0.15))
        for s in rng.sample(staff, min(len(staff), max(3, guests // 60))):
            recs.append(Rec("wage", wage_of[s], event_day + timedelta(days=rng.randint(0, 3)), s, None, event_day, hour(), booking=booking))
        if rng.random() < 0.6:
            recs.append(Rec("petty_cash", BASE["petty_cash"] * scale * math.exp(rng.gauss(0, 0.5)), event_day, rng.choice(staff), guests, event_day, hour(), rng.random() > 0.3))
    for month in range(12):
        day = start + timedelta(days=30 * month + 28)
        for s, pay in salary_of.items():
            recs.append(Rec("salary", pay, day, s, hour=hour()))
        for _ in range(rng.randint(1, 4)):
            recs.append(Rec("other_expense", BASE["other_expense"] * scale * math.exp(rng.gauss(0, 0.6)), day - timedelta(days=rng.randint(0, 25)), None, hour=hour()))
        if rng.random() < 0.5:
            recs.append(Rec("staff_advance", BASE["staff_advance"] * scale * math.exp(rng.gauss(0, 0.4)), day - timedelta(days=10), rng.choice(staff), hour=hour()))
    recs.sort(key=lambda r: r.entry_date)

    # Inject anomalies after the first 20% of the year, so there is history to compare with.
    out: list[Rec] = []
    warm = len(recs) // 5
    for i, r in enumerate(recs):
        out.append(r)
        if i < warm or rng.random() >= anomaly_rate:
            continue
        kind = rng.choice(["inflated", "inflated", "duplicate", "far_from_event", "night", "overpaid", "per_guest"])
        bad = Rec(r.kind, r.amount, r.entry_date, r.party, r.guests, r.event_date, r.hour, r.has_receipt, booking=r.booking,
                  label=1, tag=kind)
        if kind == "inflated":
            bad.amount = r.amount * rng.uniform(3, 10)
            bad.has_receipt = rng.random() > 0.5
        elif kind == "duplicate":
            if not r.party:
                continue
            bad.entry_date = r.entry_date + timedelta(days=0 if r.kind in RECURRING else rng.randint(0, 5))
        elif kind == "far_from_event":
            if not r.event_date:
                continue
            bad.entry_date = r.event_date + timedelta(days=rng.randint(30, 120))
        elif kind == "night":
            bad.hour = rng.randint(0, 4)
            bad.amount = r.amount * rng.uniform(1.5, 3)
        elif kind == "overpaid":
            bad = Rec("client_payment", r.amount, r.entry_date, "client", r.guests, r.event_date, r.hour, label=1, tag=kind,
                      overpaid=rng.uniform(0.25, 1.5))
        elif kind == "per_guest":
            if r.kind not in PER_GUEST_KINDS or not r.guests:
                continue
            bad.amount = r.amount * rng.uniform(3, 6)
        out.append(bad)
    return out


def company_matrix(recs: list[Rec]) -> tuple[np.ndarray, np.ndarray, list[Rec], list[float]]:
    """Features for every entry against the entries before it (as when it was recorded).
    Also returns, for the baseline, each entry's amount over its type's running median."""
    by_kind: dict[str, list[Rec]] = {}
    by_party: dict[tuple[str, str], list[Rec]] = {}
    rows, labels, ratios = [], [], []
    for r in recs:
        same_kind = by_kind.setdefault(r.kind, [])
        same_party = by_party.setdefault((r.kind, r.party or ""), []) if r.party else []
        vec, info = features(r, same_kind, same_party)
        rows.append(vec)
        labels.append(r.label)
        ratios.append(info["kind_ratio"] or 1.0)
        if r.label == 0:  # anomalies are corrected in real life, so they do not join the history
            same_kind.append(r)
            if r.party:
                same_party.append(r)
    return np.array(rows), np.array(labels), recs, ratios


def _prf(pred: np.ndarray, y: np.ndarray) -> dict:
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "true_positives": tp, "false_positives": fp, "missed": fn}


def train(seed: int = 7, n_train: int = 60, n_val: int = 20, n_test: int = 30) -> AnomalyDetector:
    rng = random.Random(seed)
    def batch(n):
        X, y, ratios, tags = [], [], [], []
        for _ in range(n):
            recs = simulate_company(rng)
            Xc, yc, rc, rat = company_matrix(recs)
            X.append(Xc); y.append(yc); ratios += rat; tags += [r.tag for r in rc]
        return np.vstack(X), np.concatenate(y), np.array(ratios), tags

    X_tr, y_tr, _, _ = batch(n_train)
    X_va, y_va, _, _ = batch(n_val)
    X_te, y_te, ratio_te, tags_te = batch(n_test)

    forest = IsolationForest(n_estimators=300, max_samples=512, contamination="auto", random_state=seed)
    forest.fit(X_tr)  # unsupervised: the labels are never used for fitting

    def predict(X, threshold):
        return ((-forest.score_samples(X) >= threshold) | rule_hits(X)).astype(int)

    val_scores = -forest.score_samples(X_va)
    best = max(np.quantile(val_scores, np.linspace(0.80, 0.995, 80)), key=lambda t: _prf(predict(X_va, t), y_va)["f1"])
    threshold = float(best)

    test = _prf(predict(X_te, threshold), y_te)
    forest_only = _prf((-forest.score_samples(X_te) >= threshold).astype(int), y_te)
    baseline = _prf((ratio_te >= 3).astype(int), y_te)
    pred_te = predict(X_te, threshold)
    by_type = {}
    for tag in sorted({t for t in tags_te if t}):
        idx = np.array([t == tag for t in tags_te])
        by_type[tag] = {"count": int(idx.sum()), "recall": round(float(pred_te[idx].mean()), 3)}
    metrics = {
        "method": "Isolation Forest (300 trees) on 8 currency-free features, threshold chosen on validation companies, "
                  "plus three rules (possible duplicate, recorded over 21 days after the event, client paid over 5% above quote)",
        "data": f"Simulated ledgers: {n_train} training, {n_val} validation and {n_test} test companies, "
                "currency scale varied 1000x, about 3% injected anomalies",
        "test_entries": int(len(y_te)),
        "test_anomalies": int(y_te.sum()),
        "threshold": round(threshold, 4),
        "test": test,
        "forest_only": forest_only,
        "baseline_rule": {"rule": "flag amounts at least 3x the type's median", **baseline},
        "recall_by_anomaly_type": by_type,
        "features": list(FEATURES),
    }
    return AnomalyDetector(forest, threshold, metrics)


def train_and_save() -> AnomalyDetector:
    from app.core.config import settings

    detector = train()
    detector.save(Path(settings.ai_model_dir) / MODEL_FILE)
    return detector


if __name__ == "__main__":
    import json

    model = train_and_save()
    print(json.dumps(model.metrics, indent=2))

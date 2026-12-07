"""Place search for the M6 route planner: type an address or area and get points on the map.

The backend asks OpenStreetMap's Nominatim search with an identifying User-Agent, at most one
request a second, as its usage policy asks, and caches the answers. If Nominatim fails it asks
Photon (komoot), another free OpenStreetMap search that needs no key. Results are biased toward
the company's depot, so "F-7 markaz" finds the one in Islamabad first.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import require_roles
from app.models import User
from app.modules.fleet.tiles import USER_AGENT

log = logging.getLogger(__name__)
router = APIRouter(prefix="/fleet/geocode", tags=["M6 fleet"])
MANAGE = ("owner", "manager")

NOMINATIM = "https://nominatim.openstreetmap.org"
PHOTON = "https://photon.komoot.io"


class GeoResult(BaseModel):
    name: str
    address: str
    lat: float
    lng: float


# ---------------------------------------------------------------- HTTP, throttle and cache

_lock = threading.Lock()
_last_nominatim = 0.0
_cache: OrderedDict[str, list[GeoResult]] = OrderedDict()
CACHE_SIZE = 500


def _get_json(url: str, timeout: float = 8.0):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https hosts)
        return json.loads(response.read().decode("utf-8"))


def _nominatim(path: str, params: dict):
    global _last_nominatim
    with _lock:  # at most one request a second
        wait = 1.0 - (time.monotonic() - _last_nominatim)
        if wait > 0:
            time.sleep(wait)
        _last_nominatim = time.monotonic()
    return _get_json(f"{NOMINATIM}/{path}?{urllib.parse.urlencode(params)}")


def _cached(key: str, compute) -> list[GeoResult]:
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    value = compute()
    if value:
        _cache[key] = value
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return value


# ---------------------------------------------------------------- parsing

def _from_nominatim(rows) -> list[GeoResult]:
    out = []
    for r in rows:
        address = r.get("display_name", "")
        name = r.get("name") or address.split(",")[0]
        out.append(GeoResult(name=name.strip(), address=address, lat=float(r["lat"]), lng=float(r["lon"])))
    return out


def _from_photon(data) -> list[GeoResult]:
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        lng, lat = f["geometry"]["coordinates"][:2]
        parts = [p.get(k) for k in ("name", "street", "district", "city", "state", "country")]
        parts = [x for i, x in enumerate(parts) if x and x not in parts[:i]]
        out.append(GeoResult(name=(p.get("name") or (parts[0] if parts else "Pinned place")), address=", ".join(parts), lat=lat, lng=lng))
    return out


def search(q: str, near: tuple[float, float] | None, limit: int = 8, get=None) -> list[GeoResult]:
    def compute() -> list[GeoResult]:
        params = {"q": q, "format": "jsonv2", "limit": limit, "addressdetails": 0}
        if near:
            lat, lng = near  # prefer (not limit to) about 40 km around the depot
            params["viewbox"] = f"{lng - 0.4},{lat + 0.4},{lng + 0.4},{lat - 0.4}"
        try:
            rows = (get or _nominatim)("search", params)
            if rows:
                return _from_nominatim(rows)
        except Exception as exc:
            log.warning("nominatim search failed: %s", exc)
        photon = {"q": q, "limit": limit}
        if near:
            photon.update(lat=near[0], lon=near[1])
        try:
            fetch = get or (lambda path, p: _get_json(f"{PHOTON}/{path}?{urllib.parse.urlencode(p)}"))
            return _from_photon(fetch("api", photon))
        except Exception as exc:
            log.warning("photon search failed: %s", exc)
            return []

    key = f"s|{q.strip().lower()}|{near and (round(near[0], 2), round(near[1], 2))}"
    return _cached(key, compute)


def reverse(lat: float, lng: float, get=None) -> GeoResult:
    def compute() -> list[GeoResult]:
        try:
            row = (get or _nominatim)("reverse", {"lat": lat, "lon": lng, "format": "jsonv2", "zoom": 18})
            if row and "lat" in row:
                found = _from_nominatim([row])[0]
                return [GeoResult(name=found.name, address=found.address, lat=lat, lng=lng)]
        except Exception as exc:
            log.warning("nominatim reverse failed: %s", exc)
        try:
            fetch = get or (lambda path, p: _get_json(f"{PHOTON}/{path}?{urllib.parse.urlencode(p)}"))
            found = _from_photon(fetch("reverse", {"lat": lat, "lon": lng}))
            if found:
                return [GeoResult(name=found[0].name, address=found[0].address, lat=lat, lng=lng)]
        except Exception as exc:
            log.warning("photon reverse failed: %s", exc)
        return []

    found = _cached(f"r|{lat:.5f}|{lng:.5f}", compute)
    return found[0] if found else GeoResult(name="Pinned place", address=f"{lat:.5f}, {lng:.5f}", lat=lat, lng=lng)


# ---------------------------------------------------------------- routes

@router.get("", response_model=list[GeoResult])
def geocode(q: str = Query(min_length=2, max_length=200), near_lat: float | None = Query(None, ge=-90, le=90),
            near_lng: float | None = Query(None, ge=-180, le=180), _: User = Depends(require_roles(*MANAGE))) -> list[GeoResult]:
    """Places matching an address or area name, best first."""
    near = (near_lat, near_lng) if near_lat is not None and near_lng is not None else None
    return search(q.strip(), near)


@router.get("/reverse", response_model=GeoResult)
def reverse_geocode(lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180),
                    _: User = Depends(require_roles(*MANAGE))) -> GeoResult:
    """A name and address for a point clicked on the map."""
    if lat == 0 and lng == 0:
        raise HTTPException(status_code=422, detail="Pick a point on the map")
    return reverse(lat, lng)

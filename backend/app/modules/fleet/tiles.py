"""Map tiles for the M6 live map, served through the backend.

Browsers in a Codespace get "403 Access blocked" from tile.openstreetmap.org, and free
providers such as CARTO now ask for an API key. So the browser asks *our* API for tiles and
the backend fetches them with an identifying User-Agent (as the OpenStreetMap tile usage
policy asks), keeps a disk cache so each tile is downloaded once, and falls back to the next
provider if one fails.

Providers are tried in order; set FLEET_TILE_UPSTREAMS (comma-separated, with {z} {x} {y})
to change them. The route is public because <img> tile requests cannot send a sign-in token;
it only serves map pictures for valid tile numbers.
"""

from __future__ import annotations

import logging
import os
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response

from app.core.config import settings

log = logging.getLogger(__name__)

DEFAULT_UPSTREAMS = (
    "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
)
USER_AGENT = "PULSE-FYP/1.0 (catering operations student project; fleet live map)"
CACHE_DIR = Path(settings.ai_model_dir).parent / ".tile_cache"
MAX_ZOOM = 19

router = APIRouter(prefix="/fleet/tiles", tags=["M6 fleet"])


def upstreams() -> list[str]:
    raw = os.environ.get("FLEET_TILE_UPSTREAMS", "")
    return [u.strip() for u in raw.split(",") if u.strip()] or list(DEFAULT_UPSTREAMS)


def fetch(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/png,image/*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https hosts)
        kind = response.headers.get_content_type()
        body = response.read()
    if not kind.startswith("image/") or not body:
        raise ValueError(f"not an image: {kind}")
    return body, kind


def get_tile(z: int, x: int, y: int, fetcher=fetch) -> tuple[bytes, str]:
    if not (0 <= z <= MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(status_code=404, detail="No such tile")
    cached = CACHE_DIR / str(z) / str(x) / f"{y}.img"
    if cached.exists():
        body = cached.read_bytes()
        return body, "image/png" if body[:4] == b"\x89PNG" else "image/jpeg"
    for template in upstreams():
        url = template.format(z=z, x=x, y=y)
        try:
            body, kind = fetcher(url)
        except Exception as exc:  # try the next provider
            log.warning("tile %s failed: %s", url, exc)
            continue
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(body)
        except OSError:
            pass
        return body, kind
    raise HTTPException(status_code=502, detail="No tile provider answered")


@router.get("/{z}/{x}/{y}.png")
def tile(z: int, x: int, y: int) -> Response:
    body, kind = get_tile(z, x, y)
    return Response(content=body, media_type=kind, headers={"Cache-Control": "public, max-age=604800"})

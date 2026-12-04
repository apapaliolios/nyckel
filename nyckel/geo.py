"""Geography: districts, commute estimates, geocoding (cached, polite)."""
from __future__ import annotations

import json
import math
import re
import threading
import time
from pathlib import Path

import httpx

from .config import cfg, db_path, env

UA = "Nyckel/1.0 (personal student housing search; contact via config)"


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


# ---------- districts ----------
_ALIASES = {
    "ostermalm": "Östermalm", "östermalm": "Östermalm", "lärkstaden": "Östermalm", "gärdet": "Östermalm",
    "norrmalm": "Norrmalm", "city": "Norrmalm", "hötorget": "Norrmalm",
    "vasastan": "Vasastan", "vasastaden": "Vasastan", "sankt eriksplan": "Vasastan", "odenplan": "Vasastan",
    "gamla stan": "Gamla stan", "riddarholmen": "Gamla stan",
    "södermalm": "Södermalm", "sodermalm": "Södermalm", "söder": "Södermalm", "sofo": "Södermalm",
    "hornstull": "Södermalm", "zinkensdamm": "Södermalm", "mariatorget": "Södermalm",
    "kungsholmen": "Kungsholmen", "fridhemsplan": "Kungsholmen", "kristineberg": "Kungsholmen",
    "hammarby sjöstad": "Hammarby Sjöstad", "hammarby sjostad": "Hammarby Sjöstad", "sjöstaden": "Hammarby Sjöstad",
    "liljeholmen": "Liljeholmen", "liljeholmskajen": "Liljeholmen",
    "stora essingen": "Essingeöarna", "lilla essingen": "Essingeöarna", "essingen": "Essingeöarna",
    "solna": "Solna", "hagastaden": "Solna", "frösunda": "Solna", "råsunda": "Solna", "huvudsta": "Solna",
    "bromma": "Bromma", "alvik": "Bromma", "abrahamsberg": "Bromma", "äppelviken": "Bromma",
    "lidingö": "Lidingö", "lidingo": "Lidingö",
    "nacka": "Nacka/Sickla", "sickla": "Nacka/Sickla", "nacka strand": "Nacka/Sickla", "finntorp": "Nacka/Sickla",
}


def areas() -> dict:
    return cfg()["areas"]


def district_for(lat: float | None, lng: float | None, text: str = "") -> str | None:
    """Nearest target area by normalised distance (d / radius); falls back to name matching."""
    if lat is not None and lng is not None:
        best, best_n = None, 99.0
        for name, a in areas().items():
            n = haversine_km((lat, lng), tuple(a["center"])) / a["radius"]
            if n < best_n:
                best, best_n = name, n
        if best_n <= 1.0:
            return best
        return None
    low = text.lower()
    for alias in sorted(_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return _ALIASES[alias]
    return None


def district_center(name: str) -> tuple[float, float] | None:
    a = areas().get(name)
    return tuple(a["center"]) if a else None


# ---------- commute ----------
_EXTRA_MIN = {"Lidingö": 6, "Nacka/Sickla": 5, "Bromma": 4, "Essingeöarna": 3, "Hammarby Sjöstad": 2}


def estimate_minutes(km: float, district: str | None) -> int:
    """Door-to-door heuristic calibrated on SL: walk under ~1.4 km, else T-bana/bus model."""
    if km <= 1.4:
        return max(3, round(km * 12.5))
    t = 7 + km * 2.4 + _EXTRA_MIN.get(district or "", 0)   # 7 min walk+wait, ~25 km/h effective
    return round(min(t, 75))


_rr_cache: dict[str, int] = {}


def resrobot_minutes(origin: tuple[float, float], dest: tuple[float, float]) -> int | None:
    """Real SL travel time via Trafiklab ResRobot v2.1 (free key). Optional."""
    key = env("RESROBOT_KEY")
    if not key:
        return None
    ck = f"{origin[0]:.4f},{origin[1]:.4f}>{dest[0]:.4f},{dest[1]:.4f}"
    if ck in _rr_cache:
        return _rr_cache[ck]
    try:
        r = httpx.get("https://api.resrobot.se/v2.1/trip", timeout=15, params={
            "format": "json", "accessId": key,
            "originCoordLat": origin[0], "originCoordLong": origin[1],
            "destCoordLat": dest[0], "destCoordLong": dest[1], "numF": 2,
        })
        trips = r.json().get("Trip", [])
        mins = []
        for t in trips:
            m = re.match(r"P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?", t.get("duration", ""))
            if m:
                mins.append(int(m.group(1) or 0) * 60 + int(m.group(2) or 0))
        if mins:
            _rr_cache[ck] = min(mins)
            return _rr_cache[ck]
    except Exception:
        pass
    return None


# ---------- geocoding (Nominatim, 1 req/s, disk cache) ----------
_lock = threading.Lock()
_last = [0.0]


def _cache_file() -> Path:
    p = db_path().parent / "geocache.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def geocode(query: str) -> tuple[float, float] | None:
    q = query.strip()
    if not q:
        return None
    cf = _cache_file()
    cache = json.loads(cf.read_text()) if cf.exists() else {}
    if q in cache:
        return tuple(cache[q]) if cache[q] else None
    with _lock:
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = httpx.get("https://nominatim.openstreetmap.org/search", timeout=15,
                          headers={"User-Agent": UA},
                          params={"q": f"{q}, Stockholm, Sweden", "format": "json", "limit": 1,
                                  "viewbox": "17.75,59.45,18.35,59.20", "bounded": 1})
            hits = r.json()
            res = (float(hits[0]["lat"]), float(hits[0]["lon"])) if hits else None
        except Exception:
            return None
    cache[q] = list(res) if res else None
    cf.write_text(json.dumps(cache, ensure_ascii=False))
    return res

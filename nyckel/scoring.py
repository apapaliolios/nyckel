"""Deal engine.

score = Σ wᵢ·sᵢ / Σ wᵢ  −  0.5·scam_risk         (0–100)

price   : rent vs. expected rent. Expected = prior model (base + €/m² × area multiplier)
          shrunk toward the *observed* local median ratio with a Bayesian prior:
              ratio* = (k·1 + n·median_ratio) / (k + n)
          so the model starts from priors and learns the live market as data arrives.
commute : door-to-door minutes to KTH and SSE (ResRobot when keyed, heuristic otherwise)
dates   : fit of move-in window and stay-until date
furnished, budget headroom, extras (own bathroom, balcony, washer …)
"""
from __future__ import annotations

import re
from datetime import date

from . import geo
from .config import cfg
from .models import Listing
from .textparse import scam_signals

SQM_GUESS = {1: 30, 1.5: 38, 2: 48, 2.5: 56, 3: 68, 4: 85}


def clamp(x: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, x))


def classify(l: Listing) -> str | None:
    h = cfg()["hunts"]
    stretch = 1 + cfg()["stretch_pct"] / 100
    rent = l.rent or 0
    if l.shared:
        return "room" if rent <= h["room"]["max_rent"] * stretch else None
    rooms = l.rooms
    if rooms is not None and rooms <= h["one_bed"]["max_rooms"] and rent <= h["one_bed"]["max_rent"] * stretch:
        return "one_bed"
    if (rooms is None or rooms >= h["two_bed"]["min_rooms"]) and rent <= h["two_bed"]["max_rent"] * stretch:
        if rooms is None and rent <= h["one_bed"]["max_rent"] * stretch:
            return "one_bed"
        return "two_bed"
    return None


def prior_expected(l: Listing) -> tuple[int, bool]:
    m = cfg()["market"]
    mult = cfg()["areas"].get(l.district or "", {}).get("mult", 0.8)
    estimated = False
    if l.shared:
        exp = m["room_base_sek"] + (m["own_bathroom_premium_sek"] if l.own_bathroom else 0)
    else:
        sqm = l.sqm
        if not sqm:
            sqm = SQM_GUESS.get(l.rooms or 0, 40)
            estimated = True
        exp = m["apartment_base_sek"] + m["apartment_per_sqm_sek"] * sqm
    exp *= mult ** 0.5 if l.shared else mult     # room prices vary less by district
    if l.furnished:
        exp *= 1 + m["furnished_premium_pct"] / 100
    return int(round(exp, -1)), estimated


def market_key(l: Listing) -> str:
    return f"{l.district or 'other'}|{'room' if l.shared else 'apt'}"


def expected_rent(l: Listing, market: dict[str, tuple[int, float]]) -> tuple[int, bool]:
    prior, est = prior_expected(l)
    n, med_ratio = market.get(market_key(l), (0, 1.0))
    k = cfg()["market"]["prior_strength"]
    ratio = (k * 1.0 + n * med_ratio) / (k + n)
    return int(round(prior * ratio, -1)), est


def _d(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s[:10]) if s else None
    except ValueError:
        return None


def date_score(l: Listing) -> tuple[float, str | None]:
    c = cfg()["dates"]
    e0, e1, stay = _d(c["earliest_move_in"]), _d(c["latest_move_in"]), _d(c["must_stay_until"])
    s, e = _d(l.start_date), _d(l.end_date)
    if s is None:
        s_sc, note = 60, None
    elif e0 <= s <= e1:
        s_sc, note = 100, f"Move-in {s:%d %b} fits"
    elif s < e0:
        early = (e0 - s).days
        s_sc, note = clamp(100 - early * 1.2), f"Starts {early} d early"
    else:
        late = (s - e1).days
        s_sc, note = clamp(100 - late * 3), f"Starts {late} d late"
    if e is None:
        e_sc = 85
    elif e >= stay:
        e_sc = 100
    else:
        span = max((stay - e1).days, 1)
        e_sc = clamp(100 * (1 - (stay - e).days / span) - 20)
        note = f"Ends {e:%d %b} — before {stay:%d %b}"
    return 0.5 * s_sc + 0.5 * e_sc, note


EXTRA_RE = {
    "balcony": r"balkong|balcony|terrass|terrace",
    "washer": r"tvättmaskin|washing machine|washer|tvättstuga|laundry",
    "dishwasher": r"diskmaskin|dishwasher",
    "internet incl.": r"(?:wifi|internet|bredband).{0,20}(?:ingår|included|incl)",
    "bills incl.": r"(?:el|electricity|bills|utilities|värme).{0,15}(?:ingår|included|incl)|all[- ]inclusive|allt ingår",
}


def score(l: Listing, market: dict[str, tuple[int, float]] | None = None) -> Listing:
    market = market or {}
    C = cfg()
    W = C["weights"]
    text = f"{l.title} {l.description}"
    approx = "approx-location" in l.flags
    l.reasons, l.flags = [], [f for f in l.flags if f.startswith("src:")]
    if approx:
        l.flags.append("approx-location")

    # geography
    if l.lat is not None and not approx:
        l.district = geo.district_for(l.lat, l.lng)
    else:
        l.district = geo.district_for(None, None, f"{l.address} {text}")
    if l.lat is None and l.district:
        c = geo.district_center(l.district)
        l.lat, l.lng = c
        l.flags.append("approx-location")
    if l.lat is not None:
        for camp, attr in (("KTH", "kth"), ("SSE", "sse")):
            dest = tuple(C["campuses"][camp])
            km = geo.haversine_km((l.lat, l.lng), dest)
            mins = geo.resrobot_minutes((l.lat, l.lng), dest) or geo.estimate_minutes(km, l.district)
            setattr(l, f"km_{attr}", round(km, 2))
            setattr(l, f"min_{attr}", mins)

    l.hunt = classify(l)
    if not l.district:
        if l.lat is None:
            l.flags.append("no-location")          # still listed, just not on the map
        elif not C.get("include_outside_areas"):
            l.flags.append("outside-areas")
    if l.rooms and l.rooms >= 2 and not l.shared:
        l.flags.append("fits-2")
    if l.rooms and l.rooms >= 3 and not l.shared:
        l.flags.append("true-2-bed")

    # price
    sc = {}
    if l.rent:
        exp, est = expected_rent(l, market)
        l.expected_rent = exp
        l.deal_pct = round((exp - l.rent) / exp * 100, 1)
        sc["price"] = clamp(55 + l.deal_pct * 2.2)
        if est:
            l.flags.append("sqm-estimated")
        if l.deal_pct >= 8:
            l.reasons.append(f"{l.deal_pct:.0f}% below market (≈{exp:,} kr expected)".replace(",", " "))
        elif l.deal_pct <= -10:
            l.reasons.append(f"{-l.deal_pct:.0f}% above market")
    else:
        sc["price"] = 35
        l.flags.append("no-price")

    # commute
    if l.min_kth is not None:
        avg = (l.min_kth + l.min_sse) / 2
        sc["commute"] = clamp(100 - (avg - 8) * 3.2)
        if avg <= 15:
            l.reasons.append(f"{l.min_kth} min to KTH · {l.min_sse} min to SSE")
    else:
        sc["commute"] = 40

    ds, note = date_score(l)
    sc["dates"] = ds
    if note:
        l.reasons.append(note)

    sc["furnished"] = {True: 100, None: 45, False: 15}[l.furnished]
    if l.furnished:
        l.reasons.append("Furnished")

    hunt_max = C["hunts"].get(l.hunt or "", {}).get("max_rent")
    if hunt_max and l.rent:
        head = (hunt_max - l.rent) / hunt_max
        sc["budget"] = clamp(50 + head * 250)
        if head < 0:
            l.flags.append("stretch")
    else:
        sc["budget"] = 40

    found = [k for k, p in EXTRA_RE.items() if re.search(p, text.lower())]
    extra = 30 + 15 * len(found)
    if l.shared:
        extra = 100 if l.own_bathroom else (20 if l.own_bathroom is False else 45)
        if l.own_bathroom:
            l.reasons.append("Own bathroom")
    sc["extras"] = clamp(extra)
    if found:
        l.reasons.append(", ".join(found).capitalize())

    l.parts = {k: int(round(v)) for k, v in sc.items()}
    total = sum(W[k] * sc[k] for k in W) / sum(W.values())
    l.scam_risk, why = scam_signals(text, l.deal_pct)
    if why:
        l.flags.append("scam-risk")
        l.reasons.extend(f"⚠ {w}" for w in why)
    l.score = int(round(clamp(total - 0.5 * l.scam_risk)))
    l.grade = "A+" if l.score >= 85 else "A" if l.score >= 75 else "B" if l.score >= 62 else "C" if l.score >= 50 else "D"
    return l

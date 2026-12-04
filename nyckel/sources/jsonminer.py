"""Schema-agnostic listing miner.

Modern rental sites (Next.js, Nuxt, Apollo…) ship their search results as JSON inside
the HTML. Instead of one brittle CSS scraper per site, we:
  1. pull every embedded JSON blob (ld+json, __NEXT_DATA__, __NUXT__, window.__*STATE__),
  2. walk the trees and score every dict on "listing-ness" (has a price-like key with a
     plausible SEK value + ≥2 of {title, address, size, rooms, coordinates, id}),
  3. map keys through a synonym table into a Listing.
If no JSON yields listings, a DOM fallback finds the smallest link-bearing cards whose
text contains a rent, and parses them with textparse."""
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .. import textparse
from ..models import Listing
from .base import Source, client, polite_get

SYN = {
    "rent": ["monthlyrent", "monthlycost", "rent", "hyra", "price", "monthlyprice", "cost", "amount", "pris"],
    "title": ["title", "name", "headline", "rubrik", "heading"],
    "sqm": ["squaremeters", "sqm", "size", "area", "livingarea", "yta", "boyta", "surface", "floorarea"],
    "rooms": ["roomcount", "rooms", "numberofrooms", "antalrum", "rum", "bedrooms"],
    "lat": ["lat", "latitude", "koordinatlatitud"],
    "lng": ["lng", "lon", "long", "longitude", "koordinatlongitud"],
    "address": ["address", "street", "streetaddress", "gatuadress", "route", "neighborhood", "district", "city", "locality"],
    "id": ["id", "uuid", "listingid", "objectid", "annonsid", "slug", "externalid"],
    "url": ["url", "href", "link", "permalink", "path", "canonicalurl"],
    "start": ["availablefrom", "startdate", "movein", "moveindate", "from", "inflyttningsdatum", "available"],
    "end": ["availableto", "enddate", "moveout", "to", "until"],
    "furnished": ["furnished", "isfurnished", "mobler", "möblerad"],
    "description": ["description", "body", "text", "beskrivning", "summary"],
    "image": ["image", "images", "photo", "photos", "thumbnail", "picture", "uploads"],
}


def _norm(k: str) -> str:
    return re.sub(r"[^a-zåäö]", "", k.lower())


def _get(d: dict, field: str):
    keys = {_norm(k): k for k in d}
    for s in SYN[field]:
        if s in keys:
            return d[keys[s]]
    return None


def _num(v) -> float | None:
    if isinstance(v, dict):
        v = v.get("amount") or v.get("value") or v.get("min") or v.get("price")
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        digits = re.sub(r"[^\d.]", "", v.replace(",", ".").replace(" ", ""))
        try:
            return float(digits) if digits else None
        except ValueError:
            return None
    return None


def _rent(v) -> int | None:
    n = _num(v)
    if n is None:
        return None
    for scale in (1, 0.01):              # some sites (HousingAnywhere) store cents/öre
        if 2500 <= n * scale <= 45000:
            return int(n * scale)
    return None


def json_blobs(html: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    blobs = []
    for s in soup.find_all("script"):
        t = (s.get("type") or "").lower()
        txt = s.string or s.get_text() or ""
        if not txt.strip():
            continue
        if "json" in t or s.get("id") in ("__NEXT_DATA__", "__NUXT_DATA__"):
            try:
                blobs.append(json.loads(txt))
                continue
            except json.JSONDecodeError:
                pass
        for m in re.finditer(r"window\.__[A-Z0-9_]+__\s*=\s*({.*?})\s*;?\s*(?:</script>|$|window\.)", txt, re.S):
            try:
                blobs.append(json.loads(m.group(1)))
            except json.JSONDecodeError:
                pass
    return blobs


def _walk(node, out: list[dict], depth=0):
    if depth > 40:
        return
    if isinstance(node, dict):
        out.append(node)
        for v in node.values():
            _walk(v, out, depth + 1)
    elif isinstance(node, list):
        for v in node:
            _walk(v, out, depth + 1)


def _listingness(d: dict) -> int:
    if _rent(_get(d, "rent")) is None:
        return 0
    has = sum(_get(d, f) not in (None, "", [], {}) for f in ("title", "address", "sqm", "rooms", "lat", "id"))
    geo = d.get("geo") or d.get("location") or d.get("coordinates")
    return has + (1 if isinstance(geo, dict) else 0)


def _latlng(d: dict) -> tuple[float | None, float | None]:
    lat, lng = _num(_get(d, "lat")), _num(_get(d, "lng"))
    if lat is None:
        for k in ("geo", "location", "coordinates", "point", "position"):
            g = d.get(k)
            if isinstance(g, dict):
                lat, lng = _latlng(g)
                if lat is not None:
                    break
    if lat is not None and lng is not None and 58.5 < lat < 60.5 and 16.5 < lng < 19.5:
        return lat, lng
    return None, None


def _img(v) -> list[str]:
    if isinstance(v, str) and v.startswith("http"):
        return [v]
    if isinstance(v, list):
        return [u for x in v[:4] for u in _img(x if not isinstance(x, dict) else (x.get("url") or x.get("src")))]
    if isinstance(v, dict):
        return _img(v.get("url") or v.get("src"))
    return []


def to_listing(site: str, base_url: str, d: dict) -> Listing:
    addr = _get(d, "address")
    if isinstance(addr, dict):
        addr = " ".join(str(v) for v in addr.values() if isinstance(v, (str, int)))
    title = str(_get(d, "title") or addr or "Listing")
    desc = _get(d, "description")
    desc = desc if isinstance(desc, str) else ""
    text = f"{title} {desc} {addr or ''}"
    parsed = textparse.extract(text)
    url = _get(d, "url")
    url = urljoin(base_url, url) if isinstance(url, str) else base_url
    sid = _get(d, "id")
    sid = str(sid) if sid not in (None, "") else hashlib.sha1(f"{title}{url}".encode()).hexdigest()[:12]
    lat, lng = _latlng(d)
    furn = _get(d, "furnished")
    rooms = _num(_get(d, "rooms"))
    return Listing(
        source=site, source_id=sid, url=url, title=title[:140], description=desc[:1500],
        rent=_rent(_get(d, "rent")), sqm=_num(_get(d, "sqm")) or parsed["sqm"],
        rooms=rooms if rooms and rooms < 12 else parsed["rooms"],
        shared=parsed["shared"], furnished=furn if isinstance(furn, bool) else parsed["furnished"],
        own_bathroom=parsed["own_bathroom"], address=str(addr or "")[:160], lat=lat, lng=lng,
        start_date=str(_get(d, "start") or "")[:10] or parsed["start_date"],
        end_date=str(_get(d, "end") or "")[:10] or parsed["end_date"],
        contact=parsed["contact"] or f"Contact via {site}", images=_img(_get(d, "image")),
    )


def mine_html(site: str, base_url: str, html: str) -> list[Listing]:
    cands: list[dict] = []
    for b in json_blobs(html):
        _walk(b, cands)
    good = [d for d in cands if _listingness(d) >= 2]
    # keep the most specific dicts (drop parents that merely contain a listing)
    seen, out = set(), []
    for d in sorted(good, key=lambda x: len(json.dumps(x, default=str))):
        l = to_listing(site, base_url, d)
        if l.source_id in seen:
            continue
        seen.add(l.source_id)
        out.append(l)
    return out or mine_cards(site, base_url, html)


def mine_cards(site: str, base_url: str, html: str) -> list[Listing]:
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        node = a
        for _ in range(4):  # climb to a card-sized container
            txt = node.get_text(" ", strip=True)
            if textparse.parse_rent(txt) and 30 < len(txt) < 1200:
                break
            node = node.parent or node
        else:
            continue
        url = urljoin(base_url, a["href"])
        if url in seen:
            continue
        seen.add(url)
        p = textparse.extract(txt)
        out.append(Listing(source=site, source_id=hashlib.sha1(url.encode()).hexdigest()[:12], url=url,
                           title=txt[:120], description=txt[:800], rent=p["rent"], sqm=p["sqm"],
                           rooms=p["rooms"], shared=p["shared"], furnished=p["furnished"],
                           own_bathroom=p["own_bathroom"], start_date=p["start_date"], end_date=p["end_date"],
                           contact=p["contact"] or f"Contact via {site}"))
    return out


def mine_url(site: str, url: str) -> list[Listing]:
    with client() as c:
        return mine_html(site, url, polite_get(c, url).text)


class JsonMiner(Source):
    def __init__(self, name: str, url: str):
        self.name, self.url = name, url

    def fetch(self) -> list[Listing]:
        return mine_url(self.name, self.url)

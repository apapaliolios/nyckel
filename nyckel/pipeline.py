"""Scrape → enrich → score → store. Each source is isolated: one broken site never
stops the hunt, and its error is shown in the UI health panel and the evening email."""
from __future__ import annotations

import logging
import re
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import db, geo, scoring
from .models import Listing
from .sources import enabled_sources

log = logging.getLogger("nyckel")
MAX_GEOCODES_PER_RUN = 60
STREET_RE = re.compile(r"\b([A-ZÅÄÖ][\wåäöé]*(?:\s[a-zåäö]+)?(?:gatan|vägen|gränd|backe|backen|allé|plan|torg|stigen|kajen|leden|strand)(?:\s\d{1,3}[A-Za-z]?)?)")


def enrich_and_store(listings: list[Listing], market: dict, geocode_budget: list[int]) -> tuple[int, set[str]]:
    new, uids = 0, set()
    for l in listings:
        if l.lat is None and not l.address and (m := STREET_RE.search(f"{l.title} {l.description}")):
            l.address = m.group(1)
        if l.lat is None and l.address and geocode_budget[0] > 0:
            geocode_budget[0] -= 1
            if hit := geo.geocode(l.address):
                l.lat, l.lng = hit
        scoring.score(l, market)
        uids.add(l.uid)
        if db.upsert(l):
            new += 1
    return new, uids


def run_all() -> dict:
    market = db.market_stats()
    budget = [MAX_GEOCODES_PER_RUN]
    summary = {}

    def fetch(src):
        try:
            return src, src.fetch(), None
        except Exception as e:  # noqa: BLE001 — isolate every source
            log.warning("%s failed: %s", src.name, e)
            return src, [], f"{type(e).__name__}: {e}"

    srcs = enabled_sources()
    db.retire_sources_except([s.name for s in srcs])
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(fetch, srcs))

    for src, items, err in results:
        if err:
            db.log_run(src.name, False, 0, err)
            summary[src.name] = {"ok": False, "err": err}
            continue
        try:
            new, uids = enrich_and_store(items, market, budget)
            if uids:
                for s in {l.source for l in items}:
                    db.mark_inactive(s, {l.uid for l in items if l.source == s})
            db.log_run(src.name, True, len(items))
            summary[src.name] = {"ok": True, "found": len(items), "new": new}
        except Exception as e:  # noqa: BLE001
            db.log_run(src.name, False, 0, traceback.format_exc(limit=2))
            summary[src.name] = {"ok": False, "err": str(e)}
    return summary


def rescore_all() -> int:
    """Re-score everything with the latest market medians (runs after each scrape)."""
    market = db.market_stats()
    n = 0
    for d in db.listings(active_only=True, include_dups=True):
        l = Listing(**{k: v for k, v in d.items() if k in Listing.__dataclass_fields__})
        scoring.score(l, market)
        db.upsert(l)
        n += 1
    return n


def ingest_text(text: str, url: str = "", source: str = "Manual") -> Listing:
    """Paste-an-ad / bookmarklet entry point."""
    import hashlib
    from . import textparse
    p = textparse.extract(text)
    l = Listing(source=source, source_id=hashlib.sha1((url or text[:300]).encode()).hexdigest()[:14],
                url=url or "", title=text.strip().split("\n")[0][:120], description=text[:2000],
                rent=p["rent"], sqm=p["sqm"], rooms=p["rooms"], bedrooms=p["bedrooms"], shared=p["shared"],
                furnished=p["furnished"], own_bathroom=p["own_bathroom"], start_date=p["start_date"],
                end_date=p["end_date"], contact=p["contact"] or "See original post", tags=["manual"])
    enrich_and_store([l], db.market_stats(), [3])
    return l

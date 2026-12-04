"""SQLite store. One JSON blob per listing + a few indexed columns."""
from __future__ import annotations

import json
import sqlite3
import statistics
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from .config import db_path
from .models import Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings(
  uid TEXT PRIMARY KEY, fingerprint TEXT, source TEXT, data TEXT NOT NULL,
  first_seen TEXT, last_seen TEXT, active INTEGER DEFAULT 1,
  status TEXT DEFAULT 'new', notes TEXT DEFAULT '', dup_of TEXT);
CREATE INDEX IF NOT EXISTS ix_fp ON listings(fingerprint);
CREATE TABLE IF NOT EXISTS sent(uid TEXT, edition TEXT, day TEXT, PRIMARY KEY(uid, edition, day));
CREATE TABLE IF NOT EXISTS runs(ts TEXT, source TEXT, ok INTEGER, n INTEGER, err TEXT);
"""
STATUSES = ["new", "shortlist", "contacted", "viewing", "applied", "rejected", "hidden"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    try:
        yield c
        c.commit()
    finally:
        c.close()


def upsert(l: Listing) -> bool:
    """Insert or refresh. Returns True if this is a genuinely new flat (not a cross-post)."""
    d = l.to_dict()
    fp = l.fingerprint()
    with conn() as c:
        row = c.execute("SELECT first_seen FROM listings WHERE uid=?", (l.uid,)).fetchone()
        if row:
            d["first_seen"] = row["first_seen"]
            c.execute("UPDATE listings SET data=?, fingerprint=?, last_seen=?, active=1 WHERE uid=?",
                      (json.dumps(d, ensure_ascii=False), fp, now(), l.uid))
            return False
        dup = None
        if "?" not in fp.split("|")[0] and l.rent:
            r = c.execute("SELECT uid FROM listings WHERE fingerprint=? AND uid!=? AND dup_of IS NULL",
                          (fp, l.uid)).fetchone()
            dup = r["uid"] if r else None
        c.execute("INSERT INTO listings(uid,fingerprint,source,data,first_seen,last_seen,dup_of) VALUES(?,?,?,?,?,?,?)",
                  (l.uid, fp, l.source, json.dumps(d, ensure_ascii=False), d["first_seen"], now(), dup))
        return dup is None


def mark_inactive(source: str, seen_uids: set[str]) -> None:
    """Listings a source no longer shows (rented out) go inactive after 2 days unseen."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    ph = ",".join("?" * len(seen_uids)) or "''"
    with conn() as c:
        c.execute(f"UPDATE listings SET active=0 WHERE source=? AND last_seen<? AND uid NOT IN ({ph})",
                  (source, cutoff, *seen_uids))


def listings(active_only: bool = True, since: str | None = None, include_dups: bool = False) -> list[dict]:
    q = "SELECT * FROM listings WHERE 1=1"
    args: list = []
    if active_only:
        q += " AND active=1"
    if not include_dups:
        q += " AND dup_of IS NULL"
    if since:
        q += " AND first_seen>=?"
        args.append(since)
    with conn() as c:
        out = []
        for r in c.execute(q, args):
            d = json.loads(r["data"])
            d.update(status=r["status"], notes=r["notes"], last_seen=r["last_seen"], active=bool(r["active"]))
            out.append(d)
    return out


def set_status(uid: str, status: str | None = None, notes: str | None = None) -> None:
    with conn() as c:
        if status:
            if status not in STATUSES:
                raise ValueError(status)
            c.execute("UPDATE listings SET status=? WHERE uid=?", (status, uid))
        if notes is not None:
            c.execute("UPDATE listings SET notes=? WHERE uid=?", (notes, uid))


def market_stats() -> dict[str, tuple[int, float]]:
    """Per (district|kind): n and median of rent / prior-expected. Feeds Bayesian shrinkage."""
    from .scoring import market_key, prior_expected
    groups: dict[str, list[float]] = {}
    for d in listings(active_only=False):
        if not d.get("rent") or not d.get("district"):
            continue
        l = Listing(**{k: v for k, v in d.items() if k in Listing.__dataclass_fields__})
        if l.scam_risk >= 40:
            continue
        prior, _ = prior_expected(l)
        groups.setdefault(market_key(l), []).append(l.rent / prior)
    return {k: (len(v), statistics.median(v)) for k, v in groups.items()}


def log_run(source: str, ok: bool, n: int, err: str = "") -> None:
    with conn() as c:
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (now(), source, int(ok), n, err[:500]))


def last_runs() -> list[dict]:
    from .sources import enabled_sources
    names = {s.name for s in enabled_sources()}
    with conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT source, MAX(ts) ts, ok, n, err FROM runs GROUP BY source ORDER BY source")]
    return [r for r in rows if r["source"] in names]


def mark_sent(uids: list[str], edition: str, day: str) -> None:
    with conn() as c:
        c.executemany("INSERT OR IGNORE INTO sent VALUES(?,?,?)", [(u, edition, day) for u in uids])


def already_sent(day: str) -> set[str]:
    with conn() as c:
        return {r["uid"] for r in c.execute("SELECT uid FROM sent WHERE day=?", (day,))}


def ever_sent() -> set[str]:
    with conn() as c:
        return {r["uid"] for r in c.execute("SELECT DISTINCT uid FROM sent")}


def retire_sources_except(names: list[str]) -> None:
    """Hide listings from sources that were removed from config.yaml (keeps manual adds)."""
    ph = ",".join("?" * len(names)) or "''"
    with conn() as c:
        c.execute(f"UPDATE listings SET active=0 WHERE source NOT IN ({ph}) "
                  "AND source NOT LIKE 'Saved ·%' AND source != 'Manual'", names)

"""The one data shape every source is normalised into."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


@dataclass
class Listing:
    source: str                      # "Qasa", "HousingAnywhere", "Saved · blocket.se" ...
    source_id: str                   # id inside the source
    url: str
    title: str = ""
    description: str = ""
    rent: int | None = None          # SEK / month, all-in when known
    sqm: float | None = None
    rooms: float | None = None       # Swedish "rok" count
    bedrooms: int | None = None
    shared: bool | None = None       # True = room in shared home
    furnished: bool | None = None
    own_bathroom: bool | None = None
    address: str = ""
    lat: float | None = None
    lng: float | None = None
    start_date: str | None = None    # ISO yyyy-mm-dd
    end_date: str | None = None      # None = open-ended / unknown
    contact: str = ""                # email/phone/"message via Qasa"
    images: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)   # student, short-term, first-hand ...
    first_seen: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    # ---- filled by enrichment / scoring ----
    district: str | None = None
    hunt: str | None = None          # one_bed | two_bed | room | None
    km_kth: float | None = None
    km_sse: float | None = None
    min_kth: int | None = None
    min_sse: int | None = None
    expected_rent: int | None = None
    deal_pct: float | None = None    # +18 = 18 % cheaper than market
    score: int | None = None
    grade: str | None = None
    scam_risk: int = 0
    reasons: list[str] = field(default_factory=list)
    parts: dict = field(default_factory=dict)       # sub-scores for the UI
    flags: list[str] = field(default_factory=list)

    @property
    def uid(self) -> str:
        return hashlib.sha1(f"{self.source}|{self.source_id}".encode()).hexdigest()[:16]

    def fingerprint(self) -> str:
        """Cross-source duplicate key: same place, size and price ≈ same flat."""
        lat = round(self.lat, 3) if self.lat else "?"
        lng = round(self.lng, 3) if self.lng else "?"
        rent = round((self.rent or 0) / 250)
        sqm = round(self.sqm or 0)
        return f"{lat}|{lng}|{rent}|{sqm}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["uid"] = self.uid
        return d

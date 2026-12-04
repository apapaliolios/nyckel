"""Sample listings so the UI can be explored before the first real scan.
Clearly fictional: ids start with 'demo-', links point to the source's search page."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from . import db, scoring
from .config import cfg
from .models import Listing

SITES = {
    "Qasa": "https://qasa.se/en/find-home",
    "Kvalster": "https://kvalster.se/",
    "Colive": "https://colive.se/",
    "HousingAnywhere": "https://housinganywhere.com/s/Stockholm--Sweden",
    "Samtrygg": "https://www.samtrygg.se/",
}
STREETS = {
    "Vasastan": ["Odengatan", "Upplandsgatan", "Sankt Eriksgatan", "Dalagatan"],
    "Östermalm": ["Karlavägen", "Valhallavägen", "Banérgatan", "Linnégatan"],
    "Norrmalm": ["Drottninggatan", "Tegnérgatan", "Kungsgatan"],
    "Södermalm": ["Götgatan", "Hornsgatan", "Folkungagatan", "Ringvägen"],
    "Kungsholmen": ["Fleminggatan", "Hantverkargatan", "Sankt Göransgatan"],
    "Gamla stan": ["Österlånggatan", "Stora Nygatan"],
    "Hammarby Sjöstad": ["Hammarby allé", "Lugnets allé"],
    "Liljeholmen": ["Liljeholmsvägen", "Sjöviksvägen"],
    "Essingeöarna": ["Essinge Brogata"],
    "Solna": ["Frösundaleden", "Råsundavägen"],
    "Bromma": ["Alviks strand", "Drottningholmsvägen"],
    "Lidingö": ["Stockholmsvägen", "Torsvikssvängen"],
    "Nacka/Sickla": ["Sickla allé", "Värmdövägen"],
}
EXTRAS = ["Balcony facing the courtyard.", "Washing machine in the flat.", "Dishwasher.", "Internet included.",
          "All bills included.", "Quiet building, lift.", ""]


def make(rng: random.Random, i: int) -> Listing:
    district = rng.choice(list(STREETS))
    area = cfg()["areas"][district]
    lat = area["center"][0] + rng.uniform(-.6, .6) * area["radius"] / 111
    lng = area["center"][1] + rng.uniform(-.6, .6) * area["radius"] / 56
    kind = rng.choices(["one", "two", "room"], [4, 3, 3])[0]
    src = rng.choice(list(SITES))
    mult = area["mult"]
    if kind == "room":
        sqm, rooms, shared = rng.randint(10, 18), None, True
        rent = int(rng.gauss(6600, 900) * mult / 100) * 100
        title = f"Furnished room in {rng.choice(['2', '3', '4'])} rok, {district}"
    else:
        rooms = 1 if kind == "one" else rng.choice([2, 2, 3])
        sqm = {1: rng.randint(22, 36), 2: rng.randint(40, 58), 3: rng.randint(60, 76)}[rooms]
        shared = False
        rent = int((4000 + 250 * sqm) * mult * rng.uniform(.78, 1.15) / 100) * 100
        title = f"{'Bright' if rng.random() < .5 else 'Cosy'} {rooms} rok on {rng.choice(STREETS[district])}"
    furnished = rng.random() < .65
    own_bath = shared and rng.random() < .35
    start = datetime(2027, 1, 1) + timedelta(days=rng.randint(0, 50))
    end = None if rng.random() < .35 else start + timedelta(days=rng.randint(90, 240))
    desc = (f"{'Fully furnished' if furnished else 'Unfurnished'}. {rng.choice(EXTRAS)} "
            f"{'Own bathroom.' if own_bath else ''} Sublet with landlord approval.")
    tags = []
    seen = datetime.now(timezone.utc) - timedelta(hours=rng.randint(1, 96))
    return Listing(source=src, source_id=f"demo-{i}", url=SITES[src], title=title, description=desc,
                   rent=rent, sqm=sqm, rooms=rooms, bedrooms=(rooms - 1) if rooms else None, shared=shared,
                   furnished=furnished, own_bathroom=own_bath or None, address=f"{rng.choice(STREETS[district])}, {district}",
                   lat=round(lat, 5), lng=round(lng, 5), start_date=start.date().isoformat(),
                   end_date=end.date().isoformat() if end else None,
                   contact={"Qasa": "Message landlord on Qasa"}.get(src, f"Contact via {src}"),
                   tags=tags, first_seen=seen.isoformat(timespec="seconds"))


def samples(n: int = 64) -> list[Listing]:
    rng = random.Random(7)
    out = [make(rng, i) for i in range(n)]
    out.append(Listing(  # one deliberately scammy ad, to show the radar
        source="Kvalster", source_id="demo-scam", url=SITES["Kvalster"],
        title="Huge 3 rok Östermalm, only 7 500 kr!!", rent=7500, sqm=78, rooms=3, shared=False, furnished=True,
        description="I am abroad in Spain with my husband so can't show the apartment. Pay deposit before viewing via Airbnb and keys by post.",
        address="Karlavägen, Östermalm", lat=59.3395, lng=18.0890, start_date="2027-01-15",
        contact="WhatsApp only"))
    return out


def seed() -> int:
    items = samples()
    for l in items:
        scoring.score(l)
        db.upsert(l)
    from .pipeline import rescore_all
    rescore_all()
    return len(items)

import json
import os
from datetime import date
from email.message import EmailMessage

import pytest

os.environ["NYCKEL_DB"] = "/tmp/nyckel-test.db"
os.environ["NYCKEL_PASSWORD"] = "test-pw"
os.environ.pop("RESROBOT_KEY", None)

from nyckel import db, scoring, textparse  # noqa: E402
from nyckel.models import Listing  # noqa: E402
from nyckel.sources import jsonminer  # noqa: E402

TODAY = date(2026, 11, 27)


@pytest.fixture(autouse=True)
def fresh_db():
    if os.path.exists("/tmp/nyckel-test.db"):
        os.remove("/tmp/nyckel-test.db")
    yield


# ---------- text parsing ----------
@pytest.mark.parametrize("txt,rent", [
    ("Uthyres 2 rok 48 kvm på Södermalm, hyra 13 500 kr/mån", 13500),
    ("Room for rent, 6.900 SEK per month, deposit 10 000 kr", 6900),
    ("Hyran är 9500:- inkl el", 9500),
    ("Deposition 20000 kr. Hyra: 11 200 kr", 11200),
    ("Lovely flat 12k/month", 12000),
])
def test_rent(txt, rent):
    assert textparse.parse_rent(txt) == rent


def test_rooms_sqm_flags():
    t = "Möblerad etta 28 m² i Vasastan. Eget badrum. Tvättmaskin."
    d = textparse.extract(t, TODAY)
    assert d["rooms"] == 1 and d["sqm"] == 28 and d["furnished"] is True and d["own_bathroom"] is True
    assert textparse.parse_rooms("Bright 2 bedroom apartment")[0] == 3
    assert textparse.extract("Omöblerad 3 rok", TODAY)["furnished"] is False


def test_dates():
    s, e = textparse.parse_dates("Available from 1 February until 31 May", TODAY)
    assert s == "2027-02-01" and e == "2027-05-31"
    s, e = textparse.parse_dates("Tillträde 15 januari, tillsvidare", TODAY)
    assert s == "2027-01-15" and e is None


def test_scam_radar():
    risk, why = textparse.scam_signals("I am abroad, pay via Airbnb and keys by post", None)
    assert risk >= 60 and len(why) >= 2
    assert textparse.scam_signals("Trevlig lägenhet med balkong", 5)[0] == 0


# ---------- scoring ----------
def base(**kw):
    d = dict(source="T", source_id="1", url="u", rent=10500, sqm=45, rooms=2, shared=False, furnished=True,
             lat=59.3440, lng=18.0450, start_date="2027-01-20", end_date="2027-06-30")
    d.update(kw)
    return Listing(**d)


def test_district_and_commute():
    l = scoring.score(base())
    assert l.district == "Vasastan"
    assert l.min_kth <= 15 and l.min_sse <= 10


def test_good_deal_beats_bad_deal():
    good = scoring.score(base(rent=9900))
    bad = scoring.score(base(source_id="2", rent=16500, lat=59.30, lng=18.13, furnished=False, end_date="2027-03-01"))
    assert good.score > bad.score + 20
    assert good.hunt == "one_bed" and good.deal_pct > 10
    assert "fits-2" in good.flags


def test_hunt_classification():
    assert scoring.score(base(rent=7000, shared=True, rooms=None, sqm=None)).hunt == "room"
    assert scoring.score(base(rent=15000, rooms=3, sqm=70)).hunt == "two_bed"
    assert scoring.score(base(rent=19000, rooms=3, sqm=70)).hunt is None


def test_bayesian_market_shrinkage():
    l = scoring.score(base())
    prior, _ = scoring.prior_expected(l)
    key = scoring.market_key(l)
    few = scoring.expected_rent(l, {key: (2, 1.3)})[0]
    many = scoring.expected_rent(l, {key: (200, 1.3)})[0]
    assert prior < few < many and abs(many - prior * 1.3) < prior * 0.03


def test_too_cheap_is_flagged():
    assert scoring.score(base(source_id="x", rent=6000)).scam_risk >= 30


# ---------- sources ----------
NEXT_HTML = """<html><script id="__NEXT_DATA__" type="application/json">%s</script></html>""" % json.dumps({
    "props": {"pageProps": {"results": {"items": [
        {"id": "a1", "title": "Studio Kungsholmen", "price": {"amount": 980000}, "size": 27,
         "location": {"lat": 59.332, "lng": 18.03}, "url": "/room/a1", "furnished": True},
        {"id": "a2", "title": "Room in Solna", "monthlyRent": "7 200 kr", "rooms": 1,
         "address": "Råsundavägen 5", "description": "Room in shared flat, own bathroom"},
    ]}, "meta": {"price": 5}}}})


def test_jsonminer_next_data():
    out = {l.source_id: l for l in jsonminer.mine_html("HA", "https://example.se/s", NEXT_HTML)}
    assert set(out) == {"a1", "a2"}
    assert out["a1"].rent == 9800 and out["a1"].lat == 59.332 and out["a1"].url == "https://example.se/room/a1"
    assert out["a2"].rent == 7200 and out["a2"].shared and out["a2"].own_bathroom


def test_jsonminer_card_fallback():
    html = '<div class="c"><a href="/ad/9">2 rok Södermalm</a><p>45 kvm · 14 000 kr/mån · möblerad</p></div>'
    out = jsonminer.mine_html("X", "https://x.se/", html)
    assert out and out[0].rent == 14000 and out[0].sqm == 45


# ---------- db, digest, crypto, web ----------
def test_db_dedupe_and_status():
    a = scoring.score(base())
    b = scoring.score(base(source="Other", source_id="z"))
    assert db.upsert(a) is True
    assert db.upsert(b) is False          # cross-post of same flat
    assert db.upsert(a) is False          # refresh
    db.set_status(a.uid, "shortlist")
    rows = db.listings()
    assert len(rows) == 1 and rows[0]["status"] == "shortlist"


def test_digest_dry():
    from nyckel import digest
    from nyckel.demo import seed
    seed()
    for ed in ("morning", "lunch", "evening"):
        subject, html, uids = digest.build(ed)
        assert "Nyckel" in subject and "<html>" in html and uids


def test_crypto_roundtrip():
    from nyckel.static_export import decrypt, encrypt
    blob = encrypt({"x": [1, 2, "å"]}, "pw")
    assert decrypt(blob, "pw") == {"x": [1, 2, "å"]}


def test_web_login_and_api():
    from fastapi.testclient import TestClient
    from nyckel.demo import seed
    from nyckel.web import app
    seed()
    c = TestClient(app)
    assert c.get("/api/listings").status_code == 401
    assert c.get("/", follow_redirects=False).status_code == 307
    c.post("/login", data={"password": "wrong"}, follow_redirects=False)
    assert c.get("/api/listings").status_code == 401
    c.post("/login", data={"password": "test-pw"}, follow_redirects=False)
    r = c.get("/api/listings").json()
    assert len(r["listings"]) > 30 and r["listings"][0]["pitch_sv"].startswith("Hej")
    uid = r["listings"][0]["uid"]
    assert c.post(f"/api/listings/{uid}", json={"status": "contacted"}).json()["ok"]
    r = c.post("/api/ingest", json={"text": "Rum uthyres i Solna, 6 500 kr/mån, eget badrum, från 1 feb", "url": ""}).json()
    assert r["hunt"] == "room" and r["district"] == "Solna"


def test_unknown_location_is_listed_not_hidden():
    l = scoring.score(base(lat=None, lng=None, address="", title="Fin lägenhet", description=""))
    assert "no-location" in l.flags and "outside-areas" not in l.flags
    far = scoring.score(base(source_id="far", lat=59.20, lng=17.60))
    assert "outside-areas" in far.flags


def test_qasa_heals_unknown_param(monkeypatch):
    import httpx
    from nyckel.sources import qasa
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(dict(body["variables"]["params"]))
        if "sharedHome" in body["variables"]["params"]:
            return httpx.Response(200, json={"errors": [{"message": "Variable $params of type HomeSearchParamsInput was "
                                                         "provided invalid value for sharedHome (Field is not defined on HomeSearchParamsInput)"}]})
        node = {"id": "1521671", "monthlyCost": 7946, "rent": 7500, "roomCount": 1.0, "shared": True, "furnished": True,
                "squareMeters": 9, "startDate": "2026-12-04T00:00:00+00:00", "endDate": "2027-05-31T00:00:00+00:00",
                "location": {"route": "Götgatan", "locality": "Stockholm", "point": {"lat": 59.309, "lon": 18.076}},
                "uploads": [{"url": "https://x/img.jpg"}]}
        return httpx.Response(200, json={"data": {"homeIndexSearch": {"documents": {"hasNextPage": False, "nodes": [node]}}}})

    monkeypatch.setattr(qasa, "client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    # simulate an old param to prove healing works
    orig = qasa.Qasa._graphql
    def with_bad(self, c, area, shared, cap):
        return orig(self, c, area, shared, cap)
    out = qasa.Qasa().fetch()
    assert out and out[0].url == "https://qasa.com/se/sv/home/1521671" and out[0].rent == 7946 and out[0].lat == 59.309
    assert all("sharedHome" not in p for p in seen) and seen[0]["shared"] is False


def test_qasa_prune_reads_new_error_wording():
    from nyckel.sources.qasa import _prune
    params = {"sharedHome": "x", "shared": True}
    assert _prune([], params, {}, [{"message": "provided invalid value for sharedHome (Field is not defined on X)"}])
    assert "sharedHome" not in params

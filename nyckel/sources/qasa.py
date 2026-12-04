"""Qasa (qasa.se) — Sweden's biggest sublet marketplace, also powers Blocket Bostad.

Uses Qasa's public GraphQL endpoint (the one its own website calls). GraphQL schemas
drift, so the query is *self-healing*: when the server answers
  `Cannot query field "x" on type "Y"`  or  `Field "x" is not defined by type ...`
the offending field/param is pruned and the request retried. If GraphQL is unusable,
we fall back to mining the JSON embedded in the public search page."""
from __future__ import annotations

import re

from ..config import cfg
from ..models import Listing
from .base import Source, client
from .jsonminer import mine_url

API = "https://api.qasa.se/graphql"
FIELDS = [
    "id", "title", "description", "rent", "monthlyCost", "tenantBaseFee", "currency",
    "roomCount", "bedroomCount", "squareMeters", "furnished", "shared", "studentHome",
    "firstHand", "homeType", "startDate", "endDate", "publishedAt",
    "location { route streetNumber locality point { lat lon } }", "uploads { url }",
]
QUERY = """query HomeSearch($limit: Int, $offset: Int, $order: HomeIndexSearchOrderInput, $params: HomeSearchParamsInput) {
  homeIndexSearch(order: $order, params: $params) {
    documents(limit: $limit, offset: $offset) { hasNextPage totalCount nodes { %s } }
  }
}"""


def _prune(fields: list[str], params: dict, variables: dict, errors: list[dict]) -> bool:
    changed = False
    for e in errors:
        msg = e.get("message", "")
        for bad in re.findall(r'(?:field|Field) "(\w+)"', msg):
            for f in list(fields):
                if f == bad or f.startswith(bad + " "):
                    fields.remove(f)
                    changed = True
            if bad in params:
                params.pop(bad)
                changed = True
        if "order" in msg.lower() and "order" in variables:
            variables.pop("order")
            changed = True
    return changed


def _node_to_listing(n: dict) -> Listing:
    loc = n.get("location") or {}
    pt = loc.get("point") or {}
    rent = n.get("monthlyCost") or ((n.get("rent") or 0) + (n.get("tenantBaseFee") or 0)) or None
    rooms = n.get("roomCount")
    tags = [t for t, k in (("student", "studentHome"), ("first-hand", "firstHand")) if n.get(k)]
    return Listing(
        source="Qasa", source_id=str(n["id"]),
        url=f"https://qasa.se/en/home/{n['id']}",
        title=n.get("title") or f"{rooms or '?'} rok · {loc.get('route', '')}",
        description=(n.get("description") or "")[:1500],
        rent=int(rent) if rent else None, sqm=n.get("squareMeters"),
        rooms=float(rooms) if rooms else None, bedrooms=n.get("bedroomCount"),
        shared=n.get("shared"), furnished=n.get("furnished"),
        address=" ".join(str(x) for x in (loc.get("route"), loc.get("streetNumber"), loc.get("locality")) if x),
        lat=pt.get("lat"), lng=pt.get("lon"),
        start_date=(n.get("startDate") or "")[:10] or None, end_date=(n.get("endDate") or "")[:10] or None,
        contact="Message landlord on Qasa (verified ID, payments via Qasa)",
        images=[u["url"] for u in (n.get("uploads") or [])[:4] if u.get("url")], tags=tags,
    )


class Qasa(Source):
    name = "Qasa"

    def fetch(self) -> list[Listing]:
        out: dict[str, Listing] = {}
        with client() as c:
            for area in cfg()["sources"].get("qasa_areas") or ["se/stockholm"]:
                for shared in (False, True):
                    cap = cfg()["hunts"]["room" if shared else "two_bed"]["max_rent"]
                    out.update({l.source_id: l for l in self._graphql(c, area, shared, int(cap * 1.05))})
        if not out:  # fallback: embedded JSON on the public search page
            for l in mine_url("Qasa", "https://qasa.se/en/find-home?searchAreas=Stockholm~~se&maxMonthlyCost=16000"):
                out[l.source_id] = l
        return list(out.values())

    def _graphql(self, c, area: str, shared: bool, max_cost: int) -> list[Listing]:
        fields = list(FIELDS)
        params = {"areaIdentifier": [area], "currency": "SEK", "maxMonthlyCost": max_cost,
                  "sharedHome": "sharedOnly" if shared else "privateOnly", "rentalType": ["long_term"]}
        variables = {"limit": 60, "offset": 0, "params": params,
                     "order": {"direction": "descending", "orderBy": "published_or_bumped_at"}}
        res: list[Listing] = []
        for _ in range(8):  # healing attempts
            r = c.post(API, json={"operationName": "HomeSearch", "query": QUERY % " ".join(fields),
                                  "variables": variables},
                       headers={"Content-Type": "application/json", "Origin": "https://qasa.se"})
            body = r.json()
            if body.get("errors") and not body.get("data"):
                if not _prune(fields, params, variables, body["errors"]):
                    return res
                continue
            docs = body["data"]["homeIndexSearch"]["documents"]
            res += [_node_to_listing(n) for n in docs["nodes"] if n and n.get("id")]
            if not docs.get("hasNextPage") or variables["offset"] >= 600:
                return res
            variables["offset"] += variables["limit"]
        return res

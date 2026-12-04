"""Free-text → structured fields. Used for pasted ads, the bookmarklet and as a
fallback for any source with thin structured data. Swedish + English."""
from __future__ import annotations

import re
from datetime import date

MONTHS = {
    "jan": 1, "januari": 1, "january": 1, "feb": 2, "februari": 2, "february": 2,
    "mar": 3, "mars": 3, "march": 3, "apr": 4, "april": 4, "maj": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6, "jul": 7, "juli": 7, "july": 7, "aug": 8, "augusti": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "okt": 10, "oct": 10, "oktober": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))

_NUM = r"(\d{1,2}[ . ,]?\d{3}|\d{4,5})"
RENT_PATTERNS = [  # (regex, weight, value-is-in-thousands)
    (rf"(?:hyra|hyran|rent|pris|price|kostnad|cost)\D{{0,15}}{_NUM}", 3, False),
    (rf"{_NUM}\s*(?:kr|sek|:-)\s*(?:/|per|i)?\s*(?:mån|månad|month|mo\b|mnd)", 3, False),
    (rf"{_NUM}\s*(?:kr|sek|:-)", 2, False),
    (r"(\d{1,2}(?:[.,]\d)?)\s*k\s*(?:kr|sek)?\s*(?:/|per|a|i)\s*(?:mån|month|mo)", 2, True),
]
SQM_RE = re.compile(r"(\d{2,3}(?:[.,]\d)?)\s*(?:kvm|m2|m²|sqm|sq\.?\s?m|kvadrat)", re.I)
ROK_RE = re.compile(r"(\d(?:[.,]5)?)\s*(?:rok|r\.o\.k|rum\s*(?:och|&)\s*kök|rum\b|rooms?\b(?!\s*(?:in|for|mate)))", re.I)
BED_RE = re.compile(r"(\d)\s*(?:bedrooms?|br\b|sovrum)", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"(?:\+46|0046|\b0)\s?7[02369](?:[\s-]?\d){7}")

WORD_ROOMS = {"etta": 1, "1:a": 1, "studio": 1, "tvåa": 2, "2:a": 2, "trea": 3, "3:a": 3, "fyra": 4, "4:a": 4}


def _to_int(s: str) -> int:
    return int(re.sub(r"[^\d]", "", s))


def parse_rent(text: str) -> int | None:
    low = text.lower()
    best: tuple[int, int] | None = None  # (weight, value)
    for pat, w, thousands in RENT_PATTERNS:
        for m in re.finditer(pat, low):
            before = low[max(0, m.start() - 25):m.start() + 1]
            if re.search(r"deposit|deposition|depositum|handpenning|insats", before):
                continue
            raw = m.group(1)
            val = int(float(raw.replace(",", ".")) * 1000) if thousands else _to_int(raw)
            if 2500 <= val <= 45000 and (best is None or w > best[0]):
                best = (w, val)
    return best[1] if best else None


def parse_sqm(text: str) -> float | None:
    vals = [float(m.group(1).replace(",", ".")) for m in SQM_RE.finditer(text)]
    vals = [v for v in vals if 8 <= v <= 250]
    return max(vals) if vals else None


def parse_rooms(text: str) -> tuple[float | None, int | None]:
    low = text.lower()
    rooms = bedrooms = None
    if m := BED_RE.search(low):
        bedrooms = int(m.group(1))
        rooms = bedrooms + 1.0
    if m := ROK_RE.search(low):
        rooms = float(m.group(1).replace(",", "."))
        bedrooms = bedrooms or max(int(rooms) - 1, 0)
    if rooms is None:
        for w, n in WORD_ROOMS.items():
            if re.search(rf"(?<![\w:]){re.escape(w)}\b", low):
                rooms, bedrooms = float(n), max(n - 1, 0)
                break
    return rooms, bedrooms


def _mk_date(day: int | None, month: int, today: date) -> str:
    year = today.year if month >= today.month - 1 else today.year + 1
    try:
        return date(year, month, day or 1).isoformat()
    except ValueError:
        return date(year, month, 1).isoformat()


def parse_dates(text: str, today: date | None = None) -> tuple[str | None, str | None]:
    today = today or date.today()
    low = text.lower()
    iso = re.findall(r"\b(20\d\d-\d\d-\d\d)\b", low)
    if iso:
        return iso[0], (iso[1] if len(iso) > 1 else None)
    hits = []
    for m in re.finditer(rf"(?:(\d{{1,2}})(?:st|nd|rd|th|:e|:a)?\s*(?:of\s*)?)?\b({_MON})\b\.?(?:\s*(\d{{1,2}})\b)?", low):
        day = m.group(1) or m.group(3)
        hits.append((m.start(), _mk_date(int(day) if day else None, MONTHS[m.group(2)], today)))
    start = end = None
    for pos, d in hits:
        ctx = low[max(0, pos - 22):pos]
        if re.search(r"(till|until|to|tom|t\.o\.m|through|thru|end|slut|-|–)\s*$", ctx.strip() + " ") and start:
            end = d
        elif start is None:
            start = d
        elif end is None:
            end = d
    if re.search(r"tillsvidare|until further notice|long[- ]term|no end date|obegränsad", low):
        end = None
    return start, end


def parse_flags(text: str) -> dict:
    low = text.lower()
    furnished = None
    if re.search(r"omöblerad|unfurnished|not furnished|ej möblerad", low):
        furnished = False
    elif re.search(r"möblerad|möblerat|furnished|fully equipped|fullt utrustad", low):
        furnished = True
    own_bath = True if re.search(r"eget badrum|egen toalett|egen wc|eget bad|own bathroom|private bathroom|en-?suite", low) else None
    if own_bath is None and re.search(r"delat badrum|shared bathroom|share (?:the )?bathroom", low):
        own_bath = False
    shared = None
    if re.search(r"\b(?:rum i|room in|inneboende|delad lägenhet|shared (?:flat|apartment)|kollektiv|roommate|flatmate|rum uthyres|room for rent)\b", low):
        shared = True
    if re.search(r"\b(?:hel lägenhet|hela lägenheten|entire (?:flat|apartment)|whole (?:flat|apartment))\b", low):
        shared = False
    return {"furnished": furnished, "own_bathroom": own_bath, "shared": shared}


def parse_contact(text: str) -> str:
    out = EMAIL_RE.findall(text)[:1] + [re.sub(r"\s", "", p) for p in PHONE_RE.findall(text)][:1]
    return " · ".join(out)


def extract(text: str, today: date | None = None) -> dict:
    rooms, bedrooms = parse_rooms(text)
    start, end = parse_dates(text, today)
    d = {"rent": parse_rent(text), "sqm": parse_sqm(text), "rooms": rooms, "bedrooms": bedrooms,
         "start_date": start, "end_date": end, "contact": parse_contact(text)}
    d.update(parse_flags(text))
    return d


# ---------- scam radar ----------
SCAM_RULES = [
    (r"western union|moneygram|bitcoin|crypto|gift ?card", 45, "Untraceable payment method mentioned"),
    (r"airbnb.{0,40}(?:pay|keys|nycklar|betal)|(?:pay|betal).{0,40}airbnb", 40, "‘Pay via Airbnb’ pattern (classic scam)"),
    (r"(?:keys?|nycklar(?:na)?).{0,30}(?:by post|via post|mail|skickas|courier|dhl)", 40, "Keys sent by post — no viewing"),
    (r"(?:i am|i'm|jag är|we are).{0,25}(?:abroad|utomlands|in (?:spain|uk|london|norway|africa))", 20, "Landlord ‘abroad’, can’t show"),
    (r"(?:deposit|deposition|pay).{0,30}(?:before|innan).{0,20}(?:viewing|visning|seeing|signing)", 35, "Payment before viewing"),
    (r"whatsapp only|only whatsapp|bara whatsapp|contact.{0,10}whatsapp", 12, "WhatsApp-only contact"),
    (r"god bless|my late|my husband|my wife (?:and i )?(?:work|live)", 15, "Scam-template phrasing"),
    (r"no viewing|ingen visning|can.?t show|cannot show", 30, "No viewing possible"),
]


def scam_signals(text: str, deal_pct: float | None) -> tuple[int, list[str]]:
    low = text.lower()
    risk, why = 0, []
    for pat, w, label in SCAM_RULES:
        if re.search(pat, low):
            risk += w
            why.append(label)
    if deal_pct is not None and deal_pct >= 45:
        risk += 30
        why.append(f"Price {deal_pct:.0f}% under market — too good to be true?")
    return min(risk, 100), why

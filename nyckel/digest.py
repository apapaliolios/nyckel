"""Three daily editions:
  ☀️ morning  — everything new overnight + today's top picks
  🥪 lunch    — the midday drop (landlords post at lunch; speed wins)
  🌙 evening  — new since lunch, market pulse, follow-ups, source health
"""
from __future__ import annotations

import smtplib
import ssl
import statistics
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from zoneinfo import ZoneInfo

from . import db
from .config import cfg, db_path, env

EDITIONS = {
    "morning": ("☀️", "Morgonradar", "New overnight"),
    "lunch": ("🥪", "Lunch drop", "New since this morning"),
    "evening": ("🌙", "Kvällsbrief", "New since lunch"),
}
GRADE_COLOR = {"A+": "#0fd7a0", "A": "#4ade80", "B": "#fbbf24", "C": "#94a3b8", "D": "#64748b"}
HUNT_LABEL = {"one_bed": "1-bed", "two_bed": "2-bed", "room": "Room"}


def _visible(d: dict) -> bool:
    return bool(d.get("hunt")) and d.get("status") != "hidden" and "outside-areas" not in d.get("flags", []) \
        and d.get("scam_risk", 0) < 60


def _sek(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " kr" if v else "? kr"


def card(d: dict, app: str) -> str:
    g = d.get("grade") or "?"
    meta = " · ".join(x for x in [
        f"{d['sqm']:.0f} m²" if d.get("sqm") else "", f"{d['rooms']:g} rok" if d.get("rooms") else "",
        d.get("district") or "", f"KTH {d['min_kth']}′ · SSE {d['min_sse']}′" if d.get("min_kth") else ""] if x)
    deal = f"<span style='color:#0fd7a0'>−{d['deal_pct']:.0f}% vs market</span>" if (d.get("deal_pct") or 0) >= 5 else ""
    warn = "<div style='color:#f87171;font-size:12px'>⚠ scam signals — verify before paying anything</div>" if d.get("scam_risk", 0) >= 25 else ""
    reasons = escape(" · ".join(r for r in d.get("reasons", [])[:3] if not r.startswith("⚠")))
    return f"""
<tr><td style="padding:10px 0;border-bottom:1px solid #1e293b">
 <table width="100%" cellspacing="0" cellpadding="0"><tr>
  <td width="54" valign="top"><div style="width:46px;height:46px;border-radius:12px;background:{GRADE_COLOR.get(g,'#64748b')};
     color:#0b1220;font:700 18px/46px Helvetica,Arial;text-align:center">{g}</div>
     <div style="font:11px Helvetica;color:#94a3b8;text-align:center;margin-top:2px">{d.get('score','')}</div></td>
  <td valign="top" style="font:14px/1.4 Helvetica,Arial;color:#e2e8f0">
   <div style="font-weight:700;font-size:16px">{_sek(d.get('rent'))} <span style="font-weight:400;color:#94a3b8;font-size:13px">
     {HUNT_LABEL.get(d.get('hunt'),'')} · {escape(d.get('source',''))}</span> {deal}</div>
   <div>{escape((d.get('title') or '')[:90])}</div>
   <div style="color:#94a3b8;font-size:13px">{escape(meta)}</div>
   <div style="color:#cbd5e1;font-size:12px">{reasons}</div>{warn}
   <div style="margin-top:6px"><a href="{escape(d.get('url',''))}" style="color:#38bdf8">Open ad →</a>
    &nbsp; <a href="{app}/#l-{d['uid']}" style="color:#a78bfa">Map + pitch →</a></div>
  </td></tr></table></td></tr>"""


def build(edition: str, now: datetime | None = None) -> tuple[str, str, list[str]] | None:
    tz = ZoneInfo(cfg()["schedule"]["timezone"])
    now = now or datetime.now(tz)
    icon, name, new_label = EDITIONS[edition]
    app = env("APP_URL", "http://localhost:8000")
    all_active = [d for d in db.listings() if _visible(d)]
    sent = db.ever_sent()
    fresh = sorted((d for d in all_active if d["uid"] not in sent), key=lambda d: -(d.get("score") or 0))
    top = sorted(all_active, key=lambda d: -(d.get("score") or 0))[:5]

    sections = []
    if fresh:
        sections.append((f"{new_label} · {len(fresh)}", fresh[:15]))
    if edition == "morning":
        sections.append(("Top 5 right now", top))
    if edition == "lunch" and not fresh:
        sections.append(("Still on the market — act on these", top[:3]))
    if edition == "evening":
        best = []
        for h in ("one_bed", "two_bed", "room"):
            c = [d for d in all_active if d["hunt"] == h]
            if c:
                best.append(max(c, key=lambda d: d.get("score") or 0))
        sections.append(("Best per hunt", best))
    if not any(items for _, items in sections):
        return None

    pulse = ""
    if edition == "evening":
        since = (now - timedelta(days=1)).astimezone(timezone.utc).isoformat()
        today = [d for d in db.listings(since=since) if d.get("hunt")]
        ppsqm = [d["rent"] / d["sqm"] for d in all_active if d.get("rent") and d.get("sqm") and not d.get("shared")]
        follow = [d for d in all_active if d.get("status") == "contacted"]
        health = db.last_runs()
        broken = [h["source"] for h in health if not h["ok"]]
        pulse = f"""<div style="font:13px/1.6 Helvetica;color:#cbd5e1;background:#111a2e;border-radius:12px;padding:12px 14px;margin:8px 0 16px">
          <b style="color:#e2e8f0">Market pulse</b><br>
          {len(today)} matching listings in the last 24 h · {len(all_active)} live on the map<br>
          Median whole-flat price: {statistics.median(ppsqm):.0f} kr/m²<br>
          {f'Follow up on {len(follow)} contacted listing(s) today.<br>' if follow else ''}
          {f"<span style='color:#f87171'>Sources needing attention: {escape(', '.join(broken))}</span>" if broken else 'All sources healthy ✓'}
        </div>""" if ppsqm else ""

    head = fresh[0] if fresh else top[0]
    subject = (f"{icon} Nyckel {name}: {len(fresh)} new · best {head.get('grade')} "
               f"{_sek(head.get('rent'))} {head.get('district') or ''}").strip()
    body = "".join(
        f"<h3 style='font:700 13px Helvetica;letter-spacing:.08em;text-transform:uppercase;color:#7dd3fc;margin:22px 0 4px'>{escape(t)}</h3>"
        f"<table width='100%' cellspacing='0' cellpadding='0'>{''.join(card(d, app) for d in items)}</table>"
        for t, items in sections if items)
    html = f"""<!doctype html><html><body style="margin:0;background:#0b1220">
<div style="max-width:640px;margin:0 auto;padding:22px 18px;font-family:Helvetica,Arial">
 <div style="font:800 24px Helvetica;color:#e2e8f0">{icon} {name}</div>
 <div style="font:13px Helvetica;color:#94a3b8">{now:%A %d %B, %H:%M} · Stockholm home radar</div>
 {pulse}{body}
 <p style="font:12px Helvetica;color:#64748b;margin-top:24px">Never pay a deposit before a viewing and a signed contract.
  Prefer Qasa/Samtrygg payments. · <a href="{app}" style="color:#64748b">Open Nyckel</a></p>
</div></body></html>"""
    return subject, html, [d["uid"] for _, items in sections for d in items]


def send(subject: str, html: str) -> None:
    host, port = env("SMTP_HOST", "smtp.mail.me.com"), int(env("SMTP_PORT", "587"))
    user, pwd = env("SMTP_USER"), env("SMTP_PASS")
    to = env("MAIL_TO", cfg()["profile"]["email_to"])
    if not (user and pwd):
        raise RuntimeError("SMTP_USER / SMTP_PASS missing (.env). For iCloud use an app-specific password.")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, env("MAIL_FROM", user), to
    msg.set_content("Open in an HTML-capable mail client.")
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(host, port, timeout=30) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(user, pwd)
        s.send_message(msg)


def run(edition: str, dry: bool = False) -> str:
    built = build(edition)
    if not built:
        return "nothing to send"
    subject, html, uids = built
    if dry:
        out = db_path().parent / f"digest-{edition}.html"
        out.write_text(html, encoding="utf-8")
        return f"dry-run → {out}"
    send(subject, html)
    db.mark_sent(uids, edition, datetime.now().date().isoformat())
    return f"sent: {subject}"

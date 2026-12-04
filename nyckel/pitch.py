"""Landlord pitch generator. In Stockholm the first 5–10 replies win, so a ready,
specific, trustworthy message matters as much as finding the ad."""
from __future__ import annotations

from datetime import date

from .config import cfg


def _fmt(d: str | None, lang: str) -> str:
    if not d:
        return ""
    x = date.fromisoformat(d[:10])
    months_sv = ["jan", "feb", "mars", "april", "maj", "juni", "juli", "aug", "sep", "okt", "nov", "dec"]
    return f"{x.day} {months_sv[x.month-1]}" if lang == "sv" else x.strftime("%-d %B")


def pitch(l: dict, lang: str = "sv") -> str:
    p, dts = cfg()["profile"], cfg()["dates"]
    where = l.get("district") or l.get("address") or ""
    start = _fmt(l.get("start_date") or dts["earliest_move_in"], lang)
    until = _fmt(dts["must_stay_until"], lang)
    brother = l.get("hunt") == "two_bed"
    if lang == "sv":
        who = "min bror och jag" if brother else "jag"
        return (
            f"Hej!\n\nJag såg din annons för bostaden i {where} ({l.get('rent') or '?'} kr/mån) och är mycket intresserad. "
            f"{'Vi' if brother else 'Jag'} skulle vilja flytta in från {start} och stanna minst till {until} — gärna längre.\n\n"
            f"Kort om mig: {p['about_sv']}\n\n"
            f"Jag kan visa studieintyg, pass/ID, referenser från tidigare hyresvärdar och intyg om finansiering "
            f"(sparande/CSN). Gärna kontrakt och betalning via Qasa/Samtrygg eller ett skriftligt andrahandskontrakt.\n\n"
            f"Kan {who} komma på visning i veckan? Jag är flexibel med tid.\n\nVänliga hälsningar,\n{p['name']}"
        )
    return (
        f"Hi!\n\nI saw your listing in {where} ({l.get('rent') or '?'} SEK/month) and I'm very interested. "
        f"{'My brother and I' if brother else 'I'} would like to move in from {start} and stay at least until {until} "
        f"— longer is welcome.\n\nA bit about me: {p['about_en']}\n\n"
        f"I can share proof of enrolment, passport/ID, references from previous landlords and proof of funds. "
        f"Happy to sign through Qasa/Samtrygg or a written sublet contract.\n\n"
        f"Could I come for a viewing this week? I'm flexible on time.\n\nBest regards,\n{p['name']}"
    )

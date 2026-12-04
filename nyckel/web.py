"""Web app: login → map dashboard. Also hosts the scheduler when NYCKEL_SCHEDULER=1."""
from __future__ import annotations

import hashlib
import hmac
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import db, pipeline
from .config import cfg, env
from .pitch import pitch

WEB = Path(__file__).parent / "web"
log = logging.getLogger("nyckel")


@asynccontextmanager
async def lifespan(_app):
    if env("NYCKEL_SCHEDULER", "0") == "1":
        start_scheduler()
    yield


app = FastAPI(title="Nyckel", docs_url=None, redoc_url=None, lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=env("SECRET_KEY") or hashlib.sha256(
    (env("NYCKEL_PASSWORD") or "dev").encode()).hexdigest(), https_only=env("HTTPS_ONLY", "0") == "1",
    max_age=60 * 60 * 24 * 30, same_site="lax")
app.mount("/static", StaticFiles(directory=WEB), name="static")


def authed(request: Request) -> None:
    if not request.session.get("ok"):
        raise HTTPException(401, "login required")


def client_config() -> dict:
    c = cfg()
    return {"campuses": c["campuses"], "areas": {k: v for k, v in c["areas"].items()},
            "hunts": c["hunts"], "dates": c["dates"],
            "mode": "server"}


def enrich_for_client(d: dict) -> dict:
    d["pitch_sv"], d["pitch_en"] = pitch(d, "sv"), pitch(d, "en")
    return d


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return (WEB / "login.html").read_text(encoding="utf-8")


@app.post("/login")
async def login(request: Request):
    form = await request.form()
    expected = env("NYCKEL_PASSWORD") or ""
    if expected and hmac.compare_digest(str(form.get("password", "")).encode(), expected.encode()):
        request.session["ok"] = True
        return RedirectResponse("/", status_code=303)
    time.sleep(1.5)  # slow down brute force
    return RedirectResponse("/login?e=1", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/")
def index(request: Request):
    if not request.session.get("ok"):
        return RedirectResponse("/login")
    return FileResponse(WEB / "index.html")


@app.get("/api/listings", dependencies=[Depends(authed)])
def api_listings():
    rows = [enrich_for_client(d) for d in db.listings()]
    return JSONResponse({"listings": rows, "config": client_config(), "health": db.last_runs(),
                         "generated": db.now()})


@app.post("/api/listings/{uid}", dependencies=[Depends(authed)])
async def api_update(uid: str, request: Request):
    body = await request.json()
    db.set_status(uid, body.get("status"), body.get("notes"))
    return {"ok": True}


@app.post("/api/ingest", dependencies=[Depends(authed)])
async def api_ingest(request: Request):
    body = await request.json()
    if not (body.get("text") or "").strip():
        raise HTTPException(400, "text required")
    from urllib.parse import urlparse
    host = urlparse(body.get("url") or "").netloc.replace("www.", "")
    l = pipeline.ingest_text(body["text"], body.get("url", ""), f"Saved · {host}" if host else "Manual")
    return enrich_for_client(l.to_dict())


_scraping = threading.Lock()


@app.post("/api/scrape-now", dependencies=[Depends(authed)])
def api_scrape_now():
    if not _scraping.acquire(blocking=False):
        return {"ok": False, "msg": "already running"}

    def job():
        try:
            pipeline.run_all()
            pipeline.rescore_all()
        finally:
            _scraping.release()
    threading.Thread(target=job, daemon=True).start()
    return {"ok": True, "msg": "scraping started — refresh in ~1 min"}


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ---------------- scheduler ----------------
def start_scheduler() -> None:
    from apscheduler.schedulers.background import BackgroundScheduler
    from . import digest
    s = cfg()["schedule"]
    sched = BackgroundScheduler(timezone=s["timezone"])

    def scrape():
        try:
            log.info("scrape: %s", pipeline.run_all())
            pipeline.rescore_all()
        except Exception:
            log.exception("scrape failed")

    def edition(name):
        def go():
            scrape()
            try:
                log.info("digest %s: %s", name, digest.run(name))
            except Exception:
                log.exception("digest failed")
        return go

    for name, hhmm in s["editions"].items():
        h, m = map(int, hhmm.split(":"))
        m -= 15
        if m < 0:
            h, m = h - 1, m + 60
        sched.add_job(edition(name), "cron", hour=h, minute=m, id=f"ed-{name}", misfire_grace_time=1800)
    for hhmm in s.get("extra_scrapes", []):
        h, m = map(int, hhmm.split(":"))
        sched.add_job(scrape, "cron", hour=h, minute=m, misfire_grace_time=1800)
    sched.start()
    log.info("scheduler on: %s", [str(j.trigger) for j in sched.get_jobs()])

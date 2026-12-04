"""Zero-server mode: export the dashboard as a static site with the data encrypted
(PBKDF2-SHA256 → AES-256-GCM). Host it free on GitHub Pages; only someone with the
password can decrypt — the browser does it locally with WebCrypto."""
from __future__ import annotations

import base64
import json
import os
import shutil
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from . import db
from .web import WEB, client_config, enrich_for_client

ITER = 310_000


def encrypt(payload: dict, password: str) -> dict:
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, json.dumps(payload, ensure_ascii=False).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "iter": ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def decrypt(blob: dict, password: str) -> dict:
    d = lambda x: base64.b64decode(x)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=d(blob["salt"]), iterations=blob["iter"]).derive(password.encode())
    return json.loads(AESGCM(key).decrypt(d(blob["iv"]), d(blob["ct"]), None))


def export(out: Path, password: str) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    payload = {"listings": [enrich_for_client(d) for d in db.listings()],
               "config": {**client_config(), "mode": "static"}, "health": db.last_runs(), "generated": db.now()}
    (out / "data.enc.json").write_text(json.dumps(encrypt(payload, password)))
    static = out / "static"
    if static.exists():
        shutil.rmtree(static)
    shutil.copytree(WEB, static, ignore=shutil.ignore_patterns("index.html", "login.html"))
    shutil.copy(WEB / "index.html", out / "index.html")
    (out / ".nojekyll").write_text("")
    return out

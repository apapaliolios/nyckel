"""Build a single self-contained HTML preview of the dashboard with sample data.
Usage: NYCKEL_DB=/tmp/demo.db python scripts/build_preview.py out.html"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nyckel import db  # noqa: E402
from nyckel.demo import seed  # noqa: E402
from nyckel.web import WEB, client_config, enrich_for_client  # noqa: E402

if not db.listings():
    seed()
payload = {"listings": [enrich_for_client(d) for d in db.listings()], "config": {**client_config(), "mode": "demo"},
           "health": [], "generated": db.now(),
           "note": "Sample listings (fictional) to preview the design. Your Nyckel server fills this with live ads and a full street map."}
html = (WEB / "index.html").read_text(encoding="utf-8")
css = (WEB / "vendor/leaflet.css").read_text() + "\n" + (WEB / "app.css").read_text()
js = "\n".join((WEB / f).read_text() for f in ("vendor/leaflet.js", "vendor/leaflet-heat.js", "app.js"))
data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
html = re.sub(r"<!--CSS-->.*?<!--/CSS-->", lambda _: f"<style>{css}</style>", html, flags=re.S)
html = re.sub(r"<!--JS-->.*?<!--/JS-->", lambda _: f"<script>{js.replace('</script', '<\\/script')}</script>", html, flags=re.S)
html = html.replace("<!--DATA-->", f"<script>window.NYCKEL_DEMO={data};</script>")
Path(sys.argv[1] if len(sys.argv) > 1 else "preview.html").write_text(html, encoding="utf-8")
print("ok", len(html))

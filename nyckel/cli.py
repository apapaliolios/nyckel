"""nyckel <command>

  scrape                 scan every source once, score, store
  digest EDITION [--dry] send morning | lunch | evening email (--dry writes HTML to data/)
  hunt EDITION           scrape + rescore + digest (what cron / GitHub Actions call)
  serve [--port 8000]    web UI (+ scheduler if NYCKEL_SCHEDULER=1)
  doctor                 test every source and the mail settings, print a health table
  export-static DIR      encrypted static dashboard for GitHub Pages (needs NYCKEL_PASSWORD)
  add "TEXT" [URL]       score an ad you pasted
  demo                   load sample listings (to try the UI before the first scan)
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, *rest = argv
    from . import digest, pipeline
    from .config import env

    if cmd == "scrape":
        print(json.dumps(pipeline.run_all(), indent=2, ensure_ascii=False))
        pipeline.rescore_all()
    elif cmd == "digest":
        print(digest.run(rest[0], dry="--dry" in rest))
    elif cmd == "hunt":
        print(json.dumps(pipeline.run_all(), ensure_ascii=False))
        pipeline.rescore_all()
        print(digest.run(rest[0], dry="--dry" in rest))
    elif cmd == "serve":
        import uvicorn
        port = int(rest[rest.index("--port") + 1]) if "--port" in rest else int(env("PORT", "8000"))
        uvicorn.run("nyckel.web:app", host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")
    elif cmd == "doctor":
        from .sources import enabled_sources
        for s in enabled_sources():
            try:
                items = s.fetch()
                with_geo = sum(1 for l in items if l.lat)
                print(f"✓ {s.name:<22} {len(items):>4} listings  ({with_geo} with coordinates)")
            except Exception as e:  # noqa: BLE001
                print(f"✕ {s.name:<22} {type(e).__name__}: {str(e)[:110]}")
        print("✓ SMTP configured" if env("SMTP_USER") and env("SMTP_PASS") else "✕ SMTP_USER/SMTP_PASS missing")
        print("✓ password set" if env("NYCKEL_PASSWORD") else "✕ NYCKEL_PASSWORD missing")
    elif cmd == "export-static":
        from .static_export import export
        pw = env("NYCKEL_PASSWORD")
        if not pw:
            sys.exit("NYCKEL_PASSWORD required")
        print(export(Path(rest[0] if rest else "site"), pw))
    elif cmd == "add":
        l = pipeline.ingest_text(rest[0], rest[1] if len(rest) > 1 else "")
        print(json.dumps({k: l.to_dict()[k] for k in ("hunt", "rent", "sqm", "rooms", "district", "score", "grade", "reasons")},
                         indent=2, ensure_ascii=False))
    elif cmd == "demo":
        from .demo import seed
        print(f"seeded {seed()} sample listings")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Serve the prebuilt frontend (sim/api/static, from scripts/build_frontend.sh) on the API's own port.

Registered by ``sim.api.app.create_app`` only when ``sim/api/static/index.html`` exists, and always
last, so every API route keeps priority. Dev mode (Vite on 5173 proxying /api and /ws) is unaffected:
without a built bundle nothing is registered, and with one the API port merely also answers ``/``.

* ``/api/...`` and ``/ws/...`` paths that no router matched stay JSON 404s (never index.html).
* Files that exist under the static dir are served as-is; hashed ``/assets/*`` get a long cache.
* A missing path whose last segment has a dot (``/assets/x.js``) is a 404, not index.html.
* Anything else is a client-side route: index.html (no-cache, so an update shows on reload).
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

STATIC_DIR = Path(__file__).resolve().parent / "static"
RESERVED_PREFIXES = ("api", "ws")

# Some Windows registries map .js to text/plain, which browsers refuse for module scripts.
for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"),
                    (".wasm", "application/wasm"), (".json", "application/json"),
                    (".geojson", "application/geo+json"), (".svg", "image/svg+xml")):
    mimetypes.add_type(_type, _ext)


def available(static_dir: Path = STATIC_DIR) -> bool:
    return (static_dir / "index.html").is_file()


def register(app: FastAPI, static_dir: Path = STATIC_DIR) -> bool:
    """Add the SPA catch-all route to ``app``. Returns False (and does nothing) without a bundle."""
    if not available(static_dir):
        return False
    root = static_dir.resolve()
    index = root / "index.html"

    def _resolve(path: str) -> Path | None:
        if not path:
            return None
        try:
            candidate = (root / path).resolve()
        except (OSError, ValueError):
            return None
        if candidate != root and root not in candidate.parents:
            return None  # path traversal
        return candidate if candidate.is_file() else None

    # Every method, so an unmatched POST/DELETE stays a 404 (a GET-only catch-all would turn it into 405).
    @app.api_route("/{full_path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"],
                   include_in_schema=False)
    def spa(full_path: str, request: Request) -> FileResponse:
        first = full_path.split("/", 1)[0]
        if request.method not in ("GET", "HEAD") or first in RESERVED_PREFIXES:
            raise HTTPException(status_code=404, detail="Not Found")
        f = _resolve(full_path)
        if f is not None:
            cache = "public, max-age=31536000, immutable" if first == "assets" else "public, max-age=3600"
            return FileResponse(f, headers={"Cache-Control": cache})
        if "." in full_path.rsplit("/", 1)[-1]:
            raise HTTPException(status_code=404, detail="Not Found")  # a missing file, not a route
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.state.static_site = str(root)
    return True

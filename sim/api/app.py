"""FastAPI application: ``uvicorn sim.api.app:app``. Contract: sim/api/schema.py.

Base routers (scenario, designs, runs) are always mounted; analytics routers (jobs, export) are
mounted only if they import cleanly so a broken optional module never takes the API down.
"""

from __future__ import annotations

import importlib
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sim.api.schema import API_VERSION

log = logging.getLogger(__name__)

CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
OPTIONAL_ROUTERS = ("sim.api.routes_jobs", "sim.api.routes_export", "sim.api.routes_georef", "sim.api.routes_workstation",
                    "sim.api.routes_views", "sim.api.routes_ux")


def create_app() -> FastAPI:
    app = FastAPI(title="Future Force Simulator API", version=API_VERSION)
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    from sim.api import routes_designs, routes_runs, routes_scenario

    app.include_router(routes_scenario.router)
    app.include_router(routes_designs.router)
    app.include_router(routes_runs.router)
    app.state.optional_routers = []
    for mod in OPTIONAL_ROUTERS:
        try:
            m = importlib.import_module(mod)
            app.include_router(m.router)
            app.state.optional_routers.append(mod)
        except Exception as e:  # noqa: BLE001 - optional
            log.warning("optional router %s not mounted: %s", mod, e)
    # Prebuilt frontend on the same port (`ffsim start`); a no-op unless sim/api/static/index.html
    # exists. Must stay last: it adds a GET catch-all that would shadow later routes.
    from sim.api import static_site

    static_site.register(app)
    return app


app = create_app()

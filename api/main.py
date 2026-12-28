"""FastAPI app for job-scout local web dashboard (bound to 127.0.0.1)."""
from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .routes_config import router as config_router
from .routes_jobs import router as jobs_router
from .routes_runs import router as runs_router

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "testserver"}
ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
}
_custom_ui_port = os.environ.get("JOBSCOUT_UI_PORT", "").strip()
if _custom_ui_port.isdigit() and 1 <= int(_custom_ui_port) <= 65535:
    ALLOWED_ORIGINS.update({
        f"http://localhost:{_custom_ui_port}",
        f"http://127.0.0.1:{_custom_ui_port}",
    })

app = FastAPI(title="Job Scout API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def enforce_local_host_and_origin(request: Request, call_next):
    host_header = (request.headers.get("host") or "").split(":", 1)[0].strip().lower()
    if host_header and host_header not in ALLOWED_HOSTS:
        return JSONResponse(
            status_code=403,
            content={"detail": f"Forbidden Host header: {host_header}"},
        )

    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin and origin not in ALLOWED_ORIGINS:
        return JSONResponse(
            status_code=403,
            content={"detail": f"Forbidden Origin header: {origin}"},
        )

    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}


app.include_router(jobs_router)
app.include_router(runs_router)
app.include_router(config_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.main:app", host="127.0.0.1", port=8000, reload=True)

"""Loopback-only simulator UI. These endpoints do not contact a booking platform."""

from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ROOT
from .store import Dispatch


class Review(BaseModel):
    reviewer: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=500)
    disposition: str


class Turn(BaseModel):
    visit: str
    raw: str | None = Field(default=None, max_length=1500)
    event: UUID
    revision: int
    run_id: str
    review: Review | None = None


def create_app(db=None):
    db = db or Dispatch()
    app = FastAPI(title="Shramii · local simulation", docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        from fastapi.responses import JSONResponse

        if request.method == "POST" and request.headers.get("x-simulator") != "shramii":
            return JSONResponse({"detail": "Use the local simulator"}, status_code=403)
        return await call_next(request)

    @app.get("/")
    def index():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/api/state")
    def state():
        return db.snapshot()

    @app.post("/api/batch")
    def batch():
        return db.batch()

    @app.post("/api/reset")
    def reset(fresh: bool = False):
        db.reset(fresh=fresh)
        return db.snapshot()

    @app.post("/api/turn")
    def submit(t: Turn):
        try:
            db.turn(
                t.visit,
                t.raw,
                str(t.event),
                t.revision,
                t.review.model_dump() if t.review else None,
                t.run_id,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return db.snapshot()

    app.mount("/assets", StaticFiles(directory=ROOT / "web"), name="assets")
    return app

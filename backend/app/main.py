import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import settings
from .database import Base, SessionLocal, engine
from .routers import appointments, auth, calls, doctors, live, patients
from .seed import seed_if_empty

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("clinivoice")

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Refuse to start on an unsafe production configuration.
    problems = settings.validate()
    if problems:
        for p in problems:
            log.fatal("CONFIG: %s", p)
        raise RuntimeError("Refusing to start: insecure production configuration. See logs.")

    # In production the schema is managed by Alembic (run in the entrypoint) and no
    # demo data is seeded. In dev/test we auto-create tables and seed for convenience.
    if not settings.is_production:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_if_empty(db)
        finally:
            db.close()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Clinivoice", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if settings.is_production:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    app.include_router(auth.router)
    app.include_router(calls.router)
    app.include_router(patients.router)
    app.include_router(doctors.router)
    app.include_router(appointments.router)
    app.include_router(live.router)

    @app.get("/health", tags=["health"])
    def health():
        """Liveness — process is up."""
        return {"status": "ok", "service": "clinivoice", "environment": settings.environment}

    @app.get("/ready", tags=["health"])
    def ready():
        """Readiness — database is reachable."""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {"status": "ready"}
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"status": "not-ready", "error": str(exc)}, status_code=503)

    # Minimal dashboard (served static; the full Next.js app is a later slice).
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        @app.get("/", include_in_schema=False)
        def dashboard():
            index = STATIC_DIR / "index.html"
            if index.exists():
                return FileResponse(index)
            return {"service": "medireception-ai", "docs": "/docs"}

    return app


app = create_app()

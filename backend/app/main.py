import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import settings
from backend.app.database import Base, engine
from backend.app.routers import admin, auth, datasets, predictions, public

app = FastAPI(title=settings.app_name, version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

_rate_buckets = defaultdict(deque)
_rate_lock = Lock()


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    client_ip = request.client.host if request.client else "unknown"
    limit = 8 if request.url.path in {"/api/auth/login", "/api/auth/register"} else 120
    window = 60.0
    key = (client_ip, request.url.path if limit == 8 else "general")
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_buckets[key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        too_many_requests = len(bucket) >= limit
        if not too_many_requests:
            bucket.append(now)
        if len(_rate_buckets) > 5000:
            expired_keys = [entry for entry, values in _rate_buckets.items() if not values or now - values[-1] > window]
            for entry in expired_keys:
                _rate_buckets.pop(entry, None)
    if too_many_requests:
        response = JSONResponse(status_code=429, content={"detail": "Too many requests"})
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    if settings.environment.lower() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.on_event("startup")
def initialize():
    if settings.environment.lower() == "production" and (
        settings.secret_key == "development-only-change-me" or len(settings.secret_key) < 32
    ):
        raise RuntimeError("Set a strong SECRET_KEY before running in production")
    if settings.environment.lower() == "production" and settings.cookie_samesite == "none" and not settings.cookie_secure:
        raise RuntimeError("COOKIE_SECURE must be true when COOKIE_SAMESITE is none")
    if settings.environment.lower() == "production" and not settings.cookie_secure:
        raise RuntimeError("Set COOKIE_SECURE=true for production refresh cookies")
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.model_dir).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)


app.include_router(auth.router)
app.include_router(auth.profile_router)
app.include_router(public.router)
app.include_router(predictions.router)
app.include_router(admin.router)
app.include_router(datasets.router)

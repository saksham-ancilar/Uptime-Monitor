import logging

import redis
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.routers import monitors

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Uptime Monitor API", version="1.0.0")
app.include_router(monitors.router)


@app.get("/api/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> JSONResponse:
    """Report whether the API can reach its database and the task broker."""
    checks = {"database": "ok", "redis": "ok"}

    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: database unreachable")
        checks["database"] = "unreachable"

    try:
        client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)
        client.ping()
        client.close()
    except Exception:
        logger.exception("Health check: redis unreachable")
        checks["redis"] = "unreachable"

    healthy = all(value == "ok" for value in checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", **checks},
    )

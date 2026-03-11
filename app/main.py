import uuid
from contextlib import asynccontextmanager

import fastapi
import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app import config, db, llm
from app.admin import router as admin_router
from app.logging_setup import setup_logging
from app.routes import router
from app.telemetry import init_tracing

setup_logging(level=config.settings.log_level, fmt=config.settings.log_format)
logger = structlog.get_logger()

init_tracing()


@asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    gateway_config = config.load_config()
    logger.info("Config loaded", models=len(gateway_config.models))

    pool = await db.init_pool(config.settings.database_url)
    logger.info("Database pool initialized")

    llm_router = llm.init_router(gateway_config)
    logger.info("LLM router initialized")

    app.state.db_pool = pool
    app.state.llm_router = llm_router
    app.state.gateway_config = gateway_config

    yield

    await db.close_pool(pool)
    logger.info("Database pool closed")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response


app = fastapi.FastAPI(title="LLM Gateway", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)
app.include_router(router)
app.include_router(admin_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
FastAPIInstrumentor.instrument_app(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.settings.host, port=config.settings.port)

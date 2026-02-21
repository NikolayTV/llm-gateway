import logging
from contextlib import asynccontextmanager

import fastapi

from app import config, db
from app.admin import router as admin_router
from app.routes import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    gateway_config = config.load_config()
    logger.info("Loaded config: fallbacks=%s", list(gateway_config.fallbacks.keys()))

    pool = await db.init_pool(config.settings.database_url)
    logger.info("Database pool initialized")

    app.state.db_pool = pool
    app.state.gateway_config = gateway_config

    yield

    await db.close_pool(pool)
    logger.info("Database pool closed")


app = fastapi.FastAPI(title="LLM Gateway", lifespan=lifespan)
app.include_router(router)
app.include_router(admin_router)


@app.get("/health")
async def health():
    return {"status": "ok"}

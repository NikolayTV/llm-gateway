import logging
from contextlib import asynccontextmanager

import fastapi

from app import config, db, llm
from app.admin import router as admin_router
from app.routes import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    gateway_config = config.load_config()
    logger.info(f"Loaded {len(gateway_config.models)} models from config")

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


app = fastapi.FastAPI(title="LLM Gateway", lifespan=lifespan)
app.include_router(router)
app.include_router(admin_router)


@app.get("/health")
async def health():
    return {"status": "ok"}

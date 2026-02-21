import logging

import jwt as pyjwt
from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel

from app import config, llm

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin")


async def require_admin(request: Request) -> None:
    secret = config.settings.admin_secret
    if not secret:
        raise HTTPException(status_code=403, detail="Admin API disabled")
    auth = request.headers.get("Authorization")
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(status_code=401)
    if auth[7:].strip() != secret:
        raise HTTPException(status_code=401)


class ServiceCreate(BaseModel):
    name: str


@router.post("/services", dependencies=[Depends(require_admin)])
async def create_service(body: ServiceCreate, request: Request):
    pool = request.app.state.db_pool
    try:
        await pool.execute(
            "INSERT INTO services (name) VALUES ($1)", body.name
        )
    except Exception:
        raise HTTPException(status_code=409, detail="Service already exists")
    token = pyjwt.encode(
        {"service": body.name}, config.settings.jwt_secret, algorithm="HS256"
    )
    return {"service": body.name, "token": token}


@router.get("/services", dependencies=[Depends(require_admin)])
async def list_services(request: Request):
    pool = request.app.state.db_pool
    rows = await pool.fetch("SELECT id, name, is_active, created_at FROM services ORDER BY created_at")
    return {"services": [dict(r) for r in rows]}


@router.post("/reload", dependencies=[Depends(require_admin)])
async def reload_config(request: Request):
    gateway_config = config.load_config()
    llm_router = llm.init_router(gateway_config)
    request.app.state.gateway_config = gateway_config
    request.app.state.llm_router = llm_router
    logger.info(f"Reloaded config: {len(gateway_config.models)} models")
    return {"models": len(gateway_config.models)}

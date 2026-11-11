import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.upstash import cerrar_upstash, obtener_upstash
from app.routers import health, interpret

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis = obtener_upstash()

    if redis is not None:
        try:
            await asyncio.wait_for(
                redis.ping(),
                timeout=settings.upstash_timeout_seconds,
            )
            logger.info("Upstash conectado")
        except Exception as exc:
            logger.warning("Upstash no disponible: %s", exc)

    yield

    await cerrar_upstash()


app = FastAPI(title="palette-lab-api", version="0.1.0", lifespan=lifespan)


# Contrato de error: todo error HTTP sale con code, message y detail
@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = getattr(exc, "code", "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "Error de la petición."

    return JSONResponse(
        status_code=exc.status_code,
        content={"code": code, "message": message, "detail": exc.detail},
        headers=exc.headers,
    )


# 422 de FastAPI: mismo contrato, con los detalles de validación
@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "validation_error",
            "message": "La petición no es válida.",
            "detail": exc.errors(),
        },
    )


# CORS: solo los orígenes de confianza.
# El front llama desde el BFF de Cloudflare Pages, así que esto es defensivo.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origen.strip() for origen in settings.allowed_origins.split(",") if origen.strip()
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key", "X-Client-IP"],
)

app.include_router(health.router)
app.include_router(interpret.router)

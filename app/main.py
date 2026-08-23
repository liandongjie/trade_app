from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.routes import build_router
from app.config import Settings, get_settings
from app.database import Database
from app.services.auth_service import seed_demo_users
from app.services.errors import BusinessError
from app.services.request_context import reset_request_id, set_request_id


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    database = Database(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Demo 环境启动即播种演示账号；生产环境必须由真实账号体系接管。
        if settings.demo_mode:
            with database.session() as session, session.begin():
                seed_demo_users(session)
        yield

    app = FastAPI(title="交易指令监控与操作台 API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid4().hex
        request.state.request_id = request_id
        token = set_request_id(request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            # ContextVar 必须按请求复位，避免同一 worker 的后续请求继承审计 ID。
            reset_request_id(token)

    @app.exception_handler(BusinessError)
    async def business_error_handler(_request: Request, exc: BusinessError) -> JSONResponse:
        payload = {"code": exc.code, "message": exc.message}
        if exc.current_status:
            payload["current_status"] = exc.current_status
        return JSONResponse(status_code=exc.http_status, content=payload)

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(_request: Request, _exc: IntegrityError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"code": "DATABASE_CONFLICT", "message": "数据唯一约束冲突"},
        )

    app.include_router(build_router(database, settings))
    return app


app = create_app()

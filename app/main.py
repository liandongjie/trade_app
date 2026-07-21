from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.routes import build_router
from app.config import Settings, get_settings
from app.database import Database
from app.services.errors import BusinessError


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    database = Database(settings.database_url)
    app = FastAPI(title="交易指令监控与操作台 API", version="0.1.0")
    app.state.settings = settings
    app.state.database = database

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


import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Iterator
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.serializers import (
    serialize_account,
    serialize_config,
    serialize_config_event,
    serialize_detail,
    serialize_instruction,
    serialize_signal,
    serialize_strategy,
)
from app.config import Settings
from app.database import Database
from app.domain.generation import GenerationAttemptStatus
from app.domain.roles import Role
from app.domain.state_machine import InstructionStatus
from app.models import BasketGenerationAttempt, TradeInstruction, User
from app.schemas import (
    AccountStrategyConfigRequest,
    AdvanceExecutionRequest,
    DemoActionRequest,
    DemoRebuildRequest,
    DemoSignalRequest,
    LoginRequest,
    ReasonRequest,
)
from app.services.auth_service import (
    authenticate,
    create_token,
    decode_token,
    seed_demo_users,
)
from app.services.attempt_service import find_attempt
from app.services.cache import get_cache
from app.services.config_service import config_events, list_configs, upsert_config
from app.services.demo_service import create_demo_signal, load_fixed_scenario, reset_demo_data
from app.services.demo_rebuild_scenario_service import (
    DemoRebuildNotReady,
    advance_cancellation,
    get_scenario,
    publish_v2,
    rebuild_scenario,
    refresh_account,
    reset_scenario,
    serialize_scenario,
    stop_and_cancel,
)
from app.services.errors import BusinessError
from app.services.instruction_service import (
    advance_execution,
    cancel_instruction,
    confirm_instruction,
    rebuild_instruction,
    retry_instruction,
)
from app.services.lock import scoped_lock
from app.services.query_service import (
    dashboard_summary,
    get_instruction_detail,
    list_accounts,
    list_instructions,
    list_signals,
    list_strategies,
    version_chain,
)
from app.services.signal_service import get_latest_available_signal
from app.utils.time import business_day_utc_range, ensure_utc


def _encode_cursor(generated_at: datetime, instruction_id: str) -> str:
    raw = json.dumps(
        {"g": generated_at.isoformat(), "i": instruction_id},
        separators=(",", ":"),
    ).encode("utf-8")
    return urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(urlsafe_b64decode(padded))
        return ensure_utc(datetime.fromisoformat(payload["g"])), payload["i"]
    except (ValueError, TypeError, KeyError):
        raise BusinessError("INVALID_CURSOR", "分页游标无效", http_status=422) from None


def _attempt_matches_instruction(
    session: Session, attempt: BasketGenerationAttempt, instruction: TradeInstruction
) -> bool:
    """幂等键按"同一指令的同一操作"收敛：request_id 重放只允许命中同一指令的版本链。"""
    if attempt.instruction_id == instruction.instruction_id:
        return True
    current_id = attempt.instruction_id
    seen = 0
    while current_id and seen < 20:
        row = session.get(TradeInstruction, current_id)
        if row is None:
            return False
        if row.rebuild_from_id == instruction.instruction_id:
            return True
        current_id = row.rebuild_from_id
        seen += 1
    return False


def build_router(database: Database, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    cache = get_cache(settings)

    def get_session() -> Iterator[Session]:
        session = database.session()
        try:
            yield session
        finally:
            session.close()

    def require_demo_mode() -> None:
        if not settings.demo_mode:
            raise BusinessError(
                "DEMO_MODE_DISABLED",
                "当前环境未启用 Demo 能力",
                http_status=403,
            )

    def get_current_user(
        request: Request, session: Session = Depends(get_session)
    ) -> User:
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise BusinessError("AUTH_REQUIRED", "请先登录", http_status=401)
        token = authorization[len("Bearer ") :].strip()
        payload = decode_token(token, settings.jwt_secret, expected_type="access")
        # 用独立会话校验用户，避免在路由会话上开启事务，影响后续 session.begin() 语义。
        with database.session() as auth_session:
            user = auth_session.get(User, payload.get("sub", ""))
            enabled = bool(user and user.enabled)
        if user is None or not enabled:
            raise BusinessError("USER_UNAVAILABLE", "用户不存在或已禁用", http_status=401)
        return user

    def require_pm(user: User = Depends(get_current_user)) -> User:
        if user.role is not Role.PM:
            raise BusinessError("FORBIDDEN", "需要基金经理权限", http_status=403)
        return user

    def _issue_tokens(user: User) -> JSONResponse:
        access = create_token(
            sub=user.username,
            role=user.role,
            token_type="access",
            secret=settings.jwt_secret,
            expires_in=timedelta(minutes=settings.jwt_access_expire_minutes),
        )
        refresh = create_token(
            sub=user.username,
            role=user.role,
            token_type="refresh",
            secret=settings.jwt_secret,
            expires_in=timedelta(days=settings.jwt_refresh_expire_days),
        )
        response = JSONResponse(
            {
                "access_token": access,
                "token_type": "bearer",
                "username": user.username,
                "role": user.role.value,
            }
        )
        response.set_cookie(
            "refresh_token",
            refresh,
            httponly=True,
            samesite="lax",
            secure=False,
            max_age=settings.jwt_refresh_expire_days * 86400,
            path="/api/v1/auth",
        )
        return response

    def _dashboard_cache_key() -> str:
        start, _ = business_day_utc_range(settings.business_timezone)
        return f"trade_app:dashboard:{start.date().isoformat()}"

    def _invalidate_dashboard_cache() -> None:
        cache.delete(_dashboard_cache_key())

    def _record_failed_attempt(
        instruction_id: str, request_id: str | None, message: str, actor: str
    ) -> None:
        if not request_id:
            return
        with database.session() as fail_session, fail_session.begin():
            old = fail_session.get(TradeInstruction, instruction_id)
            if old is None:
                return
            duplicate = fail_session.scalar(
                select(BasketGenerationAttempt).where(
                    BasketGenerationAttempt.request_id == request_id,
                )
            )
            if duplicate is not None:
                return
            fail_session.add(
                BasketGenerationAttempt(
                    id=f"ATT-{uuid4()}",
                    request_id=request_id,
                    strategy_id=old.strategy_id,
                    signal_id=old.signal_id,
                    account_id=old.account_id,
                    config_version=None,
                    input_snapshot=old.generation_context,
                    status=GenerationAttemptStatus.FAILED,
                    error_message=message,
                    actor=actor,
                )
            )

    @router.get("/health")
    def health(session: Session = Depends(get_session)) -> dict:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "app_env": settings.app_env, "demo_mode": settings.demo_mode}

    # ---------- 鉴权 ----------

    @router.post("/auth/login")
    def login(payload: LoginRequest, session: Session = Depends(get_session)) -> JSONResponse:
        user = authenticate(session, payload.username, payload.password)
        return _issue_tokens(user)

    @router.post("/auth/refresh")
    def refresh(request: Request, session: Session = Depends(get_session)) -> JSONResponse:
        token = request.cookies.get("refresh_token")
        if not token:
            raise BusinessError("REFRESH_REQUIRED", "缺少刷新令牌", http_status=401)
        payload = decode_token(token, settings.jwt_secret, expected_type="refresh")
        user = session.get(User, payload.get("sub", ""))
        if user is None or not user.enabled:
            raise BusinessError("USER_UNAVAILABLE", "用户不存在或已禁用", http_status=401)
        return _issue_tokens(user)

    @router.post("/auth/logout")
    def logout() -> JSONResponse:
        response = JSONResponse({"status": "logged_out"})
        response.delete_cookie("refresh_token", path="/api/v1/auth")
        return response

    # ---------- 只读查询 ----------

    @router.get("/dashboard/summary", dependencies=[Depends(get_current_user)])
    def summary(session: Session = Depends(get_session)) -> dict:
        cached = cache.get(_dashboard_cache_key())
        if cached is not None:
            return cached
        result = dashboard_summary(session, settings.business_timezone)
        cache.set(_dashboard_cache_key(), result, ttl=15)
        return result

    @router.get("/strategies", dependencies=[Depends(get_current_user)])
    def strategies(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_strategy(item, settings.business_timezone) for item in list_strategies(session)]

    @router.get("/accounts", dependencies=[Depends(get_current_user)])
    def accounts(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_account(item, settings.business_timezone) for item in list_accounts(session)]

    @router.get("/signals", dependencies=[Depends(get_current_user)])
    def signals(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_signal(item, settings.business_timezone) for item in list_signals(session)]

    @router.get("/signals/latest-available", dependencies=[Depends(get_current_user)])
    def latest_available_signal(
        strategy_id: str = Query(min_length=1),
        session: Session = Depends(get_session),
    ) -> dict:
        cache_key = f"trade_app:signal:latest:{strategy_id}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        signal = get_latest_available_signal(session, strategy_id)
        result = serialize_signal(signal, settings.business_timezone)
        cache.set(cache_key, result, ttl=15)
        return result

    @router.get("/instructions", dependencies=[Depends(get_current_user)])
    def instructions(
        strategy_id: str | None = None,
        account_id: str | None = None,
        status: InstructionStatus | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        instruction_id: str | None = None,
        include_history: bool = Query(default=False),
        limit: int | None = Query(default=None, ge=1, le=200),
        cursor: str | None = Query(default=None),
        session: Session = Depends(get_session),
    ):
        if start_time and start_time.tzinfo is None or end_time and end_time.tzinfo is None:
            raise BusinessError(
                "TIMEZONE_REQUIRED",
                "start_time 和 end_time 必须包含时区",
                http_status=422,
            )
        cursor_after = _decode_cursor(cursor) if cursor else None
        rows, has_more = list_instructions(
            session,
            strategy_id=strategy_id,
            account_id=account_id,
            status=status,
            start_time=ensure_utc(start_time) if start_time else None,
            end_time=ensure_utc(end_time) if end_time else None,
            instruction_id=instruction_id,
            include_history=include_history,
            limit=limit,
            cursor_after=cursor_after,
        )
        serialized = [
            serialize_instruction(item, settings.business_timezone, settings.demo_mode)
            for item in rows
        ]
        if limit is not None:
            next_cursor = (
                _encode_cursor(rows[-1].generated_at, rows[-1].instruction_id)
                if has_more and rows
                else None
            )
            return {"items": serialized, "next_cursor": next_cursor}
        return serialized

    @router.get("/instructions/{instruction_id}", dependencies=[Depends(get_current_user)])
    def instruction_detail(
        instruction_id: str, session: Session = Depends(get_session)
    ) -> dict:
        instruction = get_instruction_detail(session, instruction_id)
        attempt = session.scalar(
            select(BasketGenerationAttempt).where(
                BasketGenerationAttempt.instruction_id == instruction_id
            )
        )
        return serialize_detail(
            instruction,
            version_chain(session, instruction),
            settings.business_timezone,
            settings.demo_mode,
            attempt,
        )

    # ---------- 配置中心（仅 PM） ----------

    @router.get("/account-strategy-configs", dependencies=[Depends(require_pm)])
    def configs(
        account_id: str | None = None,
        strategy_id: str | None = None,
        session: Session = Depends(get_session),
    ) -> list[dict]:
        return [
            serialize_config(item, settings.business_timezone)
            for item in list_configs(session, account_id=account_id, strategy_id=strategy_id)
        ]

    @router.put("/account-strategy-configs/{account_id}/{strategy_id}")
    def upsert_account_strategy_config(
        account_id: str,
        strategy_id: str,
        payload: AccountStrategyConfigRequest,
        user: User = Depends(require_pm),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            config = upsert_config(
                session,
                account_id=account_id,
                strategy_id=strategy_id,
                config_snapshot=payload.config_snapshot,
                actor=user.username,
            )
        _invalidate_dashboard_cache()
        return serialize_config(config, settings.business_timezone)

    @router.get("/account-strategy-configs/{config_id}/events", dependencies=[Depends(require_pm)])
    def account_strategy_config_events(
        config_id: int, session: Session = Depends(get_session)
    ) -> list[dict]:
        return [
            serialize_config_event(event, settings.business_timezone)
            for event in config_events(session, config_id)
        ]

    # ---------- 交易员操作 ----------

    @router.post("/instructions/{instruction_id}/confirm")
    def confirm(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = confirm_instruction(
                session,
                instruction_id,
                reason=payload.reason if payload else None,
                actor=user.username,
            )
        _invalidate_dashboard_cache()
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/rebuild")
    def rebuild(
        instruction_id: str,
        request: Request,
        payload: ReasonRequest | None = None,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        request_id = request.headers.get("X-Request-ID")
        with database.session() as read_session:
            detail = get_instruction_detail(read_session, instruction_id)
        with scoped_lock(settings, f"rebuild:{detail.account_id}"):
            with session.begin():
                existing = find_attempt(session, request_id)
                if (
                    existing is not None
                    and existing.status is GenerationAttemptStatus.SUCCEEDED
                    and _attempt_matches_instruction(
                        session, existing, detail
                    )
                ):
                    rebuilt = get_instruction_detail(session, existing.instruction_id)
                elif (
                    existing is not None
                    and existing.status is GenerationAttemptStatus.FAILED
                ):
                    # FAILED request-id 已代表一次完整失败，禁止重用后落到数据库唯一约束。
                    raise BusinessError(
                        "REQUEST_ID_PREVIOUSLY_FAILED",
                        "request_id 对应的重建已执行且失败，请使用新的 request_id",
                        http_status=409,
                    )
                elif existing is not None:
                    raise BusinessError(
                        "REQUEST_ID_REUSED",
                        "request_id 已被其他指令使用，请为本次操作使用新的 request_id",
                        http_status=409,
                    )
                else:
                    try:
                        rebuilt = rebuild_instruction(
                            session,
                            instruction_id,
                            reason=payload.reason if payload else None,
                            actor=user.username,
                            request_id=request_id,
                        )
                    except BusinessError as exc:
                        _record_failed_attempt(
                            instruction_id, request_id, exc.message, user.username
                        )
                        raise
        _invalidate_dashboard_cache()
        return serialize_instruction(rebuilt, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/cancel")
    def cancel(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = cancel_instruction(
                session,
                instruction_id,
                reason=payload.reason if payload else None,
                actor=user.username,
            )
        _invalidate_dashboard_cache()
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/retry")
    def retry(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = retry_instruction(
                session,
                instruction_id,
                reason=payload.reason if payload else None,
                actor=user.username,
            )
        _invalidate_dashboard_cache()
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    # ---------- Demo 能力 ----------

    @router.post(
        "/instructions/{instruction_id}/advance-execution",
        dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
    )
    def advance(
        instruction_id: str,
        payload: AdvanceExecutionRequest,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = advance_execution(
                session,
                instruction_id,
                target_progress=payload.target_progress,
                actor=user.username,
            )
        _invalidate_dashboard_cache()
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post(
        "/demo/signals",
        dependencies=[Depends(require_pm), Depends(require_demo_mode)],
    )
    def demo_signal(
        payload: DemoSignalRequest,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        if payload.signal_time and payload.signal_time.tzinfo is None:
            raise BusinessError(
                "TIMEZONE_REQUIRED", "signal_time 必须包含时区", http_status=422
            )
        weights = [weight.model_dump(mode="json") for weight in payload.weights]
        with session.begin():
            signal, generated = create_demo_signal(
                session,
                strategy_id=payload.strategy_id,
                signal_time=payload.signal_time,
                weights=weights,
                actor=user.username,
            )
        cache.delete(f"trade_app:signal:latest:{payload.strategy_id}")
        _invalidate_dashboard_cache()
        return {"signal_id": signal.id, "instruction_ids": [item.instruction_id for item in generated]}

    @router.post(
        "/demo/reset",
        dependencies=[Depends(require_pm), Depends(require_demo_mode)],
    )
    def reset(session: Session = Depends(get_session)) -> dict:
        with session.begin():
            reset_demo_data(session)
        cache.clear()
        return {"status": "reset", "records_remaining": 0}

    @router.post(
        "/demo/scenarios/fixed",
        dependencies=[Depends(require_pm), Depends(require_demo_mode)],
        include_in_schema=settings.demo_mode,
    )
    def fixed_scenario(
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            result = load_fixed_scenario(
                session, settings.business_timezone, actor=user.username
            )
        cache.clear()
        return result

    # 新场景路由只在 Demo 环境注册，避免 OpenAPI 在关闭时暴露控制接口。
    if settings.demo_mode:

        @router.get("/demo/scenarios/{scenario_id}", dependencies=[Depends(get_current_user)])
        def demo_rebuild_scenario(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            return serialize_scenario(session, get_scenario(session, scenario_id))

        @router.post(
            "/demo/scenarios/{scenario_id}/reset",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def reset_demo_rebuild_scenario(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = reset_scenario(session, scenario_id)
            return serialize_scenario(session, state)

        @router.post(
            "/demo/scenarios/{scenario_id}/publish-v2",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def publish_demo_v2(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = publish_v2(session, scenario_id)
            return serialize_scenario(session, state)

        @router.post(
            "/demo/scenarios/{scenario_id}/stop-and-cancel",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def stop_demo_basket(
            scenario_id: str,
            payload: DemoActionRequest,
            user: User = Depends(get_current_user),
            session: Session = Depends(get_session),
        ) -> dict:
            with session.begin():
                state = stop_and_cancel(
                    session,
                    scenario_id,
                    request_id=payload.request_id,
                    actor_id=user.username,
                )
            return serialize_scenario(session, state)

        @router.post(
            "/demo/scenarios/{scenario_id}/advance-cancellation",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def advance_demo_cancellation(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = advance_cancellation(session, scenario_id)
            return serialize_scenario(session, state)

        @router.post(
            "/demo/scenarios/{scenario_id}/refresh-account",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def refresh_demo_account(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = refresh_account(session, scenario_id)
            return serialize_scenario(session, state)

        @router.post(
            "/demo/scenarios/{scenario_id}/rebuild",
            dependencies=[Depends(get_current_user), Depends(require_demo_mode)],
        )
        def rebuild_demo_basket(
            scenario_id: str,
            payload: DemoRebuildRequest,
            user: User = Depends(get_current_user),
            session: Session = Depends(get_session),
        ) -> dict:
            try:
                with session.begin():
                    state = rebuild_scenario(
                        session,
                        scenario_id,
                        request_id=payload.request_id,
                        actor_id=user.username,
                        reason=payload.reason,
                    )
            except DemoRebuildNotReady as exc:
                return JSONResponse(
                    status_code=exc.http_status,
                    content={
                        "code": exc.code,
                        "message": exc.message,
                        "blocking_reasons": exc.blocking_reasons,
                    },
                )
            return serialize_scenario(session, state)

    return router

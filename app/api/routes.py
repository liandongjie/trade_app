from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.serializers import (
    serialize_account,
    serialize_detail,
    serialize_instruction,
    serialize_signal,
    serialize_strategy,
)
from app.config import Settings
from app.database import Database
from app.domain.state_machine import InstructionStatus
from app.schemas import (
    AdvanceExecutionRequest,
    DemoActionRequest,
    DemoRebuildRequest,
    DemoSignalRequest,
    ReasonRequest,
)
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
from app.utils.time import ensure_utc


def build_router(database: Database, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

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

    @router.get("/health")
    def health(session: Session = Depends(get_session)) -> dict:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "app_env": settings.app_env, "demo_mode": settings.demo_mode}

    @router.get("/dashboard/summary")
    def summary(session: Session = Depends(get_session)) -> dict:
        return dashboard_summary(session, settings.business_timezone)

    @router.get("/strategies")
    def strategies(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_strategy(item, settings.business_timezone) for item in list_strategies(session)]

    @router.get("/accounts")
    def accounts(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_account(item, settings.business_timezone) for item in list_accounts(session)]

    @router.get("/signals")
    def signals(session: Session = Depends(get_session)) -> list[dict]:
        return [serialize_signal(item, settings.business_timezone) for item in list_signals(session)]

    @router.get("/signals/latest-available")
    def latest_available_signal(
        strategy_id: str = Query(min_length=1),
        session: Session = Depends(get_session),
    ) -> dict:
        signal = get_latest_available_signal(session, strategy_id)
        return serialize_signal(signal, settings.business_timezone)

    @router.get("/instructions")
    def instructions(
        strategy_id: str | None = None,
        account_id: str | None = None,
        status: InstructionStatus | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        instruction_id: str | None = None,
        include_history: bool = Query(default=False),
        session: Session = Depends(get_session),
    ) -> list[dict]:
        if start_time and start_time.tzinfo is None or end_time and end_time.tzinfo is None:
            raise BusinessError(
                "TIMEZONE_REQUIRED",
                "start_time 和 end_time 必须包含时区",
                http_status=422,
            )
        rows = list_instructions(
            session,
            strategy_id=strategy_id,
            account_id=account_id,
            status=status,
            start_time=ensure_utc(start_time) if start_time else None,
            end_time=ensure_utc(end_time) if end_time else None,
            instruction_id=instruction_id,
            include_history=include_history,
        )
        return [
            serialize_instruction(item, settings.business_timezone, settings.demo_mode)
            for item in rows
        ]

    @router.get("/instructions/{instruction_id}")
    def instruction_detail(
        instruction_id: str, session: Session = Depends(get_session)
    ) -> dict:
        instruction = get_instruction_detail(session, instruction_id)
        return serialize_detail(
            instruction,
            version_chain(session, instruction),
            settings.business_timezone,
            settings.demo_mode,
        )

    @router.post("/instructions/{instruction_id}/confirm")
    def confirm(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        session: Session = Depends(get_session),
    ) -> dict:
        # 路由只负责开启事务；状态、明细和事件必须整体成功或整体回滚。
        with session.begin():
            instruction = confirm_instruction(
                session, instruction_id, reason=payload.reason if payload else None
            )
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/rebuild")
    def rebuild(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = rebuild_instruction(
                session, instruction_id, reason=payload.reason if payload else None
            )
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/cancel")
    def cancel(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = cancel_instruction(
                session, instruction_id, reason=payload.reason if payload else None
            )
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/instructions/{instruction_id}/retry")
    def retry(
        instruction_id: str,
        payload: ReasonRequest | None = None,
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = retry_instruction(
                session, instruction_id, reason=payload.reason if payload else None
            )
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post(
        "/instructions/{instruction_id}/advance-execution",
        dependencies=[Depends(require_demo_mode)],
    )
    def advance(
        instruction_id: str,
        payload: AdvanceExecutionRequest,
        session: Session = Depends(get_session),
    ) -> dict:
        with session.begin():
            instruction = advance_execution(
                session, instruction_id, target_progress=payload.target_progress
            )
        return serialize_instruction(instruction, settings.business_timezone, settings.demo_mode)

    @router.post("/demo/signals", dependencies=[Depends(require_demo_mode)])
    def demo_signal(
        payload: DemoSignalRequest, session: Session = Depends(get_session)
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
            )
        return {"signal_id": signal.id, "instruction_ids": [item.instruction_id for item in generated]}

    @router.post("/demo/reset", dependencies=[Depends(require_demo_mode)])
    def reset(session: Session = Depends(get_session)) -> dict:
        with session.begin():
            reset_demo_data(session)
        return {"status": "reset", "records_remaining": 0}

    @router.post(
        "/demo/scenarios/fixed",
        dependencies=[Depends(require_demo_mode)],
        include_in_schema=settings.demo_mode,
    )
    def fixed_scenario(session: Session = Depends(get_session)) -> dict:
        with session.begin():
            result = load_fixed_scenario(session, settings.business_timezone)
        return result

    # 新场景路由只在 Demo 环境注册，避免 OpenAPI 在关闭时暴露控制接口。
    if settings.demo_mode:

        @router.get("/demo/scenarios/{scenario_id}")
        def demo_rebuild_scenario(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            return serialize_scenario(get_scenario(session, scenario_id))

        @router.post("/demo/scenarios/{scenario_id}/reset")
        def reset_demo_rebuild_scenario(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = reset_scenario(session, scenario_id)
            return serialize_scenario(state)

        @router.post("/demo/scenarios/{scenario_id}/publish-v2")
        def publish_demo_v2(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = publish_v2(session, scenario_id)
            return serialize_scenario(state)

        @router.post("/demo/scenarios/{scenario_id}/stop-and-cancel")
        def stop_demo_basket(
            scenario_id: str,
            payload: DemoActionRequest,
            session: Session = Depends(get_session),
        ) -> dict:
            with session.begin():
                state = stop_and_cancel(
                    session,
                    scenario_id,
                    request_id=payload.request_id,
                    actor_id=payload.actor_id,
                )
            return serialize_scenario(state)

        @router.post("/demo/scenarios/{scenario_id}/advance-cancellation")
        def advance_demo_cancellation(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = advance_cancellation(session, scenario_id)
            return serialize_scenario(state)

        @router.post("/demo/scenarios/{scenario_id}/refresh-account")
        def refresh_demo_account(
            scenario_id: str, session: Session = Depends(get_session)
        ) -> dict:
            with session.begin():
                state = refresh_account(session, scenario_id)
            return serialize_scenario(state)

        @router.post("/demo/scenarios/{scenario_id}/rebuild")
        def rebuild_demo_basket(
            scenario_id: str,
            payload: DemoRebuildRequest,
            session: Session = Depends(get_session),
        ) -> dict:
            try:
                with session.begin():
                    state = rebuild_scenario(
                        session,
                        scenario_id,
                        request_id=payload.request_id,
                        actor_id=payload.actor_id,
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
            return serialize_scenario(state)

    return router

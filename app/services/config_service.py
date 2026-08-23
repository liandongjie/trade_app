from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.calculation import as_decimal
from app.models import (
    AccountStrategyConfig,
    AccountStrategyConfigEvent,
    Strategy,
    TradeAccount,
)
from app.services.errors import BusinessError
from app.utils.time import utc_now

ALLOWED_KEYS = {"cash_reserve_ratio", "constraints", "banned_symbols"}


def validate_snapshot(config_snapshot: dict) -> dict:
    unknown = set(config_snapshot) - ALLOWED_KEYS
    if unknown:
        raise BusinessError(
            "INVALID_CONFIG_KEYS",
            f"配置包含不支持的字段: {sorted(unknown)}",
            http_status=422,
        )
    cash_reserve = config_snapshot.get("cash_reserve_ratio")
    if cash_reserve is not None:
        value = as_decimal(cash_reserve)
        if not (Decimal("0") <= value <= Decimal("1")):
            raise BusinessError(
                "INVALID_CASH_RESERVE_RATIO",
                "现金预留比例必须在 0 到 1 之间",
                http_status=422,
            )
        config_snapshot["cash_reserve_ratio"] = str(value)
    constraints = config_snapshot.get("constraints")
    if constraints is not None and not isinstance(constraints, dict):
        raise BusinessError("INVALID_CONSTRAINTS", "constraints 必须是对象", http_status=422)
    banned = config_snapshot.get("banned_symbols")
    if banned is not None and not isinstance(banned, list):
        raise BusinessError("INVALID_BANNED_SYMBOLS", "banned_symbols 必须是数组", http_status=422)
    return config_snapshot


def latest_config(
    session: Session, account_id: str, strategy_id: str
) -> AccountStrategyConfig | None:
    return session.scalar(
        select(AccountStrategyConfig).where(
            AccountStrategyConfig.account_id == account_id,
            AccountStrategyConfig.strategy_id == strategy_id,
            AccountStrategyConfig.enabled.is_(True),
        )
    )


def list_configs(
    session: Session, *, account_id: str | None = None, strategy_id: str | None = None
) -> list[AccountStrategyConfig]:
    statement = select(AccountStrategyConfig)
    if account_id:
        statement = statement.where(AccountStrategyConfig.account_id == account_id)
    if strategy_id:
        statement = statement.where(AccountStrategyConfig.strategy_id == strategy_id)
    return list(session.scalars(statement.order_by(AccountStrategyConfig.account_id, AccountStrategyConfig.strategy_id)))


def upsert_config(
    session: Session,
    *,
    account_id: str,
    strategy_id: str,
    config_snapshot: dict,
    actor: str,
) -> AccountStrategyConfig:
    account = session.get(TradeAccount, account_id)
    if account is None:
        raise BusinessError("ACCOUNT_NOT_FOUND", "交易账户不存在", http_status=404)
    strategy = session.get(Strategy, strategy_id)
    if strategy is None:
        raise BusinessError("STRATEGY_NOT_FOUND", "策略不存在", http_status=404)
    snapshot = validate_snapshot(dict(config_snapshot))
    existing = session.scalar(
        select(AccountStrategyConfig).where(
            AccountStrategyConfig.account_id == account_id,
            AccountStrategyConfig.strategy_id == strategy_id,
        )
    )
    changed_at = utc_now()
    if existing is None:
        config = AccountStrategyConfig(
            account_id=account_id,
            strategy_id=strategy_id,
            version=1,
            config_snapshot=snapshot,
            enabled=True,
            created_by=actor,
            updated_by=actor,
            created_at=changed_at,
            updated_at=changed_at,
        )
        session.add(config)
        session.flush()
        _record_event(session, config, "CREATED", actor, {"config_snapshot": snapshot})
        return config
    existing.version += 1
    existing.config_snapshot = snapshot
    existing.enabled = True
    existing.updated_by = actor
    existing.updated_at = changed_at
    session.flush()
    _record_event(
        session,
        existing,
        "UPDATED",
        actor,
        {"config_snapshot": snapshot, "previous_version": existing.version - 1},
    )
    return existing


def _record_event(
    session: Session,
    config: AccountStrategyConfig,
    action: str,
    actor: str,
    detail: dict,
) -> None:
    session.add(
        AccountStrategyConfigEvent(
            config_id=config.id,
            action=action,
            version=config.version,
            actor=actor,
            detail=detail,
            created_at=utc_now(),
        )
    )


def config_events(
    session: Session, config_id: int
) -> list[AccountStrategyConfigEvent]:
    return list(
        session.scalars(
            select(AccountStrategyConfigEvent)
            .where(AccountStrategyConfigEvent.config_id == config_id)
            .order_by(AccountStrategyConfigEvent.id)
        )
    )

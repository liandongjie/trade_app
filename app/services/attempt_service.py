from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.generation import GenerationAttemptStatus
from app.models import BasketGenerationAttempt
from app.services.request_context import current_request_id
from app.utils.time import utc_now


def new_attempt_id() -> str:
    return f"ATT-{uuid4()}"


def start_attempt(
    session: Session,
    *,
    strategy_id: str,
    signal_id: str,
    account_id: str,
    config_version: int | None,
    input_snapshot: dict,
    actor: str,
    request_id: str | None = None,
    attempt_id: str | None = None,
    inherit_request_id: bool = True,
) -> BasketGenerationAttempt:
    attempt = BasketGenerationAttempt(
        id=attempt_id or new_attempt_id(),
        request_id=request_id or (current_request_id() if inherit_request_id else None),
        strategy_id=strategy_id,
        signal_id=signal_id,
        account_id=account_id,
        config_version=config_version,
        input_snapshot=input_snapshot,
        status=GenerationAttemptStatus.PENDING,
        actor=actor,
    )
    session.add(attempt)
    session.flush()
    return attempt
def mark_succeeded(session: Session, attempt: BasketGenerationAttempt, instruction_id: str) -> None:
    attempt.status = GenerationAttemptStatus.SUCCEEDED
    attempt.instruction_id = instruction_id
    attempt.error_message = None
    attempt.updated_at = utc_now()
    session.flush()


def mark_failed(
    session: Session,
    attempt: BasketGenerationAttempt,
    message: str,
) -> None:
    attempt.status = GenerationAttemptStatus.FAILED
    attempt.error_message = message
    attempt.updated_at = utc_now()
    session.flush()


def find_attempt(
    session: Session, request_id: str | None
) -> BasketGenerationAttempt | None:
    if not request_id:
        return None
    return session.scalar(
        select(BasketGenerationAttempt).where(
            BasketGenerationAttempt.request_id == request_id,
        )
    )

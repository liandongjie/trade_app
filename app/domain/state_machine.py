from enum import StrEnum


class InstructionStatus(StrEnum):
    PENDING_CONFIRM = "PENDING_CONFIRM"
    CONFIRMED = "CONFIRMED"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    CANCELED = "CANCELED"
    PARTIALLY_CANCELED = "PARTIALLY_CANCELED"
    REPLACED = "REPLACED"
    ERROR = "ERROR"


class ItemStatus(StrEnum):
    PENDING = "PENDING"
    PARTIALLY_EXECUTED = "PARTIALLY_EXECUTED"
    COMPLETED = "COMPLETED"
    CANCELED = "CANCELED"
    PARTIALLY_CANCELED = "PARTIALLY_CANCELED"


class EventType(StrEnum):
    GENERATED = "GENERATED"
    CONFIRMED = "CONFIRMED"
    REBUILT = "REBUILT"
    CANCELED = "CANCELED"
    EXECUTION_ADVANCED = "EXECUTION_ADVANCED"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"
    RETRIED = "RETRIED"


class Action(StrEnum):
    CONFIRM = "confirm"
    REBUILD = "rebuild"
    CANCEL = "cancel"
    ADVANCE_EXECUTION = "advance_execution"
    RETRY = "retry"
    DETAIL = "detail"


# 状态机是允许操作的唯一来源；接口按钮提示和写操作校验都复用此映射。
ALLOWED_ACTIONS: dict[InstructionStatus, tuple[Action, ...]] = {
    InstructionStatus.PENDING_CONFIRM: (
        Action.CONFIRM,
        Action.REBUILD,
        Action.CANCEL,
        Action.DETAIL,
    ),
    InstructionStatus.CONFIRMED: (
        Action.REBUILD,
        Action.CANCEL,
        Action.ADVANCE_EXECUTION,
        Action.DETAIL,
    ),
    InstructionStatus.EXECUTING: (
        Action.ADVANCE_EXECUTION,
        Action.CANCEL,
        Action.DETAIL,
    ),
    InstructionStatus.COMPLETED: (Action.DETAIL,),
    InstructionStatus.CANCELED: (Action.DETAIL,),
    InstructionStatus.PARTIALLY_CANCELED: (Action.DETAIL,),
    InstructionStatus.REPLACED: (Action.DETAIL,),
    InstructionStatus.ERROR: (Action.RETRY, Action.REBUILD, Action.DETAIL),
}


def _actions_for(status: InstructionStatus, *, has_execution: bool) -> tuple[Action, ...]:
    actions = ALLOWED_ACTIONS[status]
    if status is InstructionStatus.ERROR and has_execution:
        return tuple(action for action in actions if action is not Action.REBUILD)
    return actions


def allowed_actions(
    status: InstructionStatus, *, demo_mode: bool, has_execution: bool = False
) -> list[str]:
    actions = _actions_for(status, has_execution=has_execution)
    return [
        action.value
        for action in actions
        if demo_mode or action is not Action.ADVANCE_EXECUTION
    ]


def action_is_allowed(
    status: InstructionStatus, action: Action, *, has_execution: bool = False
) -> bool:
    return action in _actions_for(status, has_execution=has_execution)

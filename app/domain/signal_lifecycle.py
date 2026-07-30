from enum import StrEnum


class SignalStatus(StrEnum):
    UPDATING = "UPDATING"
    AVAILABLE = "AVAILABLE"
    FAILED = "FAILED"

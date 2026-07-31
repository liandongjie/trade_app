from pydantic import BaseModel, Field, field_validator


class DemoActionRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    actor_id: str = Field(min_length=1, max_length=128)

    @field_validator("request_id", "actor_id", mode="before")
    @classmethod
    def strip_identifier(cls, value):
        return value.strip() if isinstance(value, str) else value


class DemoRebuildRequest(DemoActionRequest):
    reason: str = Field(min_length=1, max_length=64)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        return value.strip() if isinstance(value, str) else value

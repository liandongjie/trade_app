from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    demo_mode: bool = True
    database_url: str = "sqlite:///./data/trade_demo.db"
    business_timezone: str = "Asia/Shanghai"
    jwt_secret: str = "dev-secret-change-before-production"
    jwt_access_expire_minutes: int = 30
    jwt_refresh_expire_days: int = 7
    redis_url: str = ""
    cache_enabled: bool = True
    db_pool_size: int = 10
    db_max_overflow: int = 20

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

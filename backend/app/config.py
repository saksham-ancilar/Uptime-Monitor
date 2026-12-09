from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables.

    Defaults match the service names in docker-compose.yml, so the stack
    works with no .env file at all.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://uptime:uptime@db:5432/uptime"
    redis_url: str = "redis://redis:6379/0"

    # Blank means "log alerts instead of sending them".
    slack_webhook_url: str = ""

    # Seconds to wait for a site before counting the check as failed.
    check_timeout_seconds: float = 10.0
    # Consecutive failed checks before a site is marked down.
    failure_threshold: int = 2
    # Delay before re-checking a site whose last check failed but which is
    # not yet confirmed down.
    retry_interval_seconds: int = 10
    # Checks older than this are deleted by the daily cleanup task.
    check_retention_days: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()

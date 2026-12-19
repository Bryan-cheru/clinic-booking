from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SLOT_MINUTES = 30


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost/clinic_dev"
    timezone: str = "Africa/Nairobi"
    cancel_cutoff_minutes: int = 180
    min_notice_minutes: int = 60
    # After this many missed appointments, a patient must talk to the clinic before booking again.
    missed_limit: int = 3
    # Admin endpoints refuse every request until a key is set.
    admin_key: str = ""
    # Returns login codes in the API response, as no SMS provider is connected. Never use with real patients.
    demo_mode: bool = False

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, value: str) -> str:
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


settings = Settings()

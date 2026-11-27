"""Server configuration loaded from environment / .env via Pydantic Settings."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    port: int = 8000
    db_path: str = "data/stat_test_kit.db"
    secret_key: str = Field(default="dev-insecure-secret-key-change-me-32bytes")
    trust_proxy_headers: bool = False
    cors_origins: list[str] = Field(default_factory=list)

    # 2C4G Resource Guardrails
    max_concurrent_light: int = 4
    max_concurrent_heavy: int = 1
    heavy_queue_timeout_seconds: float = 3.0
    compute_timeout_seconds: float = 5.0
    sim_cache_maxsize: int = 256
    sim_cache_ttl_seconds: int = 1800

    # Input & Simulation Ceilings
    max_group_size: int = 5000
    max_total_obs: int = 20000
    max_anova_groups: int = 10
    max_contingency_dim: int = 10
    guest_max_boot: int = 2000
    user_max_boot: int = 5000
    guest_max_sim: int = 2000
    user_max_sim: int = 10000
    max_sim_n: int = 500

    # Quotas (UTC+8 Daily Reset) & NAT-Safe Limits
    guest_daily_light: int = 15
    guest_daily_heavy: int = 5
    ip_guest_daily_light: int = 300
    ip_guest_daily_heavy: int = 100
    user_daily_light: int = 150
    user_daily_heavy: int = 40
    ip_burst_per_minute: int = 60
    max_api_keys_per_user: int = 3

    # Email OTP Settings
    mail_mode: Literal["console", "smtp"] = "console"
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_use_ssl: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    otp_email_cooldown_seconds: int = 60
    otp_max_per_email_hour: int = 5
    otp_max_per_ip_hour: int = 30
    max_daily_emails: int = 200

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors(cls, v: object) -> list[str]:
        if v is None or v == "":
            return []
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        if isinstance(v, list):
            return [str(item).strip() for item in v if str(item).strip()]
        return []

    def validate_startup(self) -> None:
        if self.mail_mode == "smtp":
            insecure_defaults = {
                "dev-insecure-secret-key-change-me-32bytes",
                "change-me-to-a-strong-32-char-random-secret-key",
            }
            if len(self.secret_key) < 32 or self.secret_key in insecure_defaults:
                raise ValueError("生产环境 (MAIL_MODE=smtp) 必须设置不少于 32 位且非默认值的强随机 SECRET_KEY")
            missing = [
                name
                for name, val in [
                    ("SMTP_HOST", self.smtp_host),
                    ("SMTP_USERNAME", self.smtp_username),
                    ("SMTP_PASSWORD", self.smtp_password),
                    ("SMTP_FROM", self.smtp_from),
                ]
                if not val
            ]
            if missing:
                raise ValueError(f"MAIL_MODE=smtp 缺少必填配置: {', '.join(missing)}")

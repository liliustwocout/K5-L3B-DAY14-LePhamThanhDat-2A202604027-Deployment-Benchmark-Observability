"""
Config — 12-Factor: mọi cấu hình đọc từ biến môi trường.
"""
import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Settings:
    port: int = field(default_factory=lambda: int(os.getenv("PORT") or "8000"))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT") or "development")
    log_level: str = field(default_factory=lambda: (os.getenv("LOG_LEVEL") or "INFO").upper())
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", ""))
    redis_url: str = field(
        default_factory=lambda: os.getenv("REDIS_URL") or "redis://localhost:6379/0"
    )
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE") or "10")
    )
    daily_budget_usd: float = field(
        default_factory=lambda: float(
            os.getenv("DAILY_BUDGET_USD") or os.getenv("MONTHLY_BUDGET_USD") or "1.0"
        )
    )
    monthly_budget_usd: float = field(
        default_factory=lambda: float(os.getenv("MONTHLY_BUDGET_USD") or "10.0")
    )


settings = Settings()

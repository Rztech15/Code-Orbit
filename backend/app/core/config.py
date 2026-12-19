from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_SECRET = "change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"  # development | staging | production
    app_name: str = "CodeOrbit API"
    api_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:5173"

    database_url: str = "postgresql+psycopg://codeorbit:change-me@localhost:5432/codeorbit"

    secret_key: str = _DEFAULT_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    email_token_hours: int = 24
    reset_token_minutes: int = 60
    cookie_secure: bool = False  # must be True in staging and production
    cookie_samesite: str = "lax"

    cors_origins: str = "http://localhost:5173"

    # Number of reverse proxies in front of the API that you control (0 = none). Only then is
    # X-Forwarded-For trusted to find the real client address for rate limits and audit logs.
    trusted_proxies: int = 0
    rate_limit_enabled: bool = True
    max_request_bytes: int = 2 * 1024 * 1024

    # Code execution. Student code never runs in this process; it goes to a separate runner service.
    # Leave runner_url empty to disable running code (submissions then return 503).
    runner_url: str = ""
    runner_secret: str = ""
    execution_rate_per_minute: int = 10
    execution_max_active_jobs: int = 3
    execution_job_stale_seconds: int = 120

    # Learning assistant daily question limits (free plan is limited, premium expanded).
    # These numbers are starting hypotheses to validate with real usage.
    assistant_free_daily: int = 10
    assistant_premium_daily: int = 100
    # Search matches shown per reply
    assistant_max_results: int = 3

    # Manual Easypaisa payments. Students send money to this account and submit the transaction id;
    # an admin checks it in the Easypaisa app. Leave the number empty to turn payments off.
    # These are personal contact details: set them in .env, never commit real values.
    payment_easypaisa_number: str = ""
    payment_account_title: str = ""
    support_whatsapp: str = ""
    support_email: str = ""

    # Email. "console" only logs the message and is allowed in development only.
    email_backend: str = "console"  # console | smtp
    email_from: str = "no-reply@codeorbit.example"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""

    @property
    def is_production_like(self) -> bool:
        return self.app_env in ("staging", "production")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.runner_url and len(self.runner_secret) < 32:
            raise ValueError("RUNNER_SECRET must be at least 32 characters when RUNNER_URL is set")
        if self.runner_url.startswith("http://") and self.is_production_like:
            raise ValueError("RUNNER_URL must use https outside development")
        if self.is_production_like:
            if self.secret_key == _DEFAULT_SECRET or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be a random value of at least 32 characters")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true outside development")
            if self.email_backend == "console":
                raise ValueError("EMAIL_BACKEND=console is not allowed outside development")
        return self


settings = Settings()

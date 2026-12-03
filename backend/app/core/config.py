"""Application settings, read from environment variables (and an optional .env file).

Nothing secret has a default value: a missing DATABASE_URL fails fast at startup.
"""

from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # backend/.env wins over the repository-level .env used by docker compose.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    # SQLAlchemy URL, e.g. postgresql+psycopg://user:password@localhost:5432/kitchen
    database_url: SecretStr

    # Comma separated list of allowed browser origins (CORS allowlist).
    cors_origins: str = "http://localhost:5173"

    # --- Sessions / cookies -------------------------------------------------
    session_cookie_name: str = "kitchen_session"
    # A normal login: absolute lifetime, and how long it may sit without any user activity.
    session_absolute_hours: int = Field(default=12, ge=1, le=24 * 30)
    session_idle_minutes: int = Field(default=120, ge=1)
    # "Remember me" login: lives this long on that device, with no idle timeout. Logout and a
    # password change still end it immediately.
    session_remember_days: int = Field(default=30, ge=1, le=365)
    # None = automatic: Secure in every environment except "development".
    cookie_secure: bool | None = None
    cookie_domain: str | None = None

    # --- Password policy (seed, kitchen user management, `python -m app.accounts`) -------
    # Simple, memorable passwords are allowed; see app/core/passwords.py for the exact rules.
    password_min_length: int = Field(default=8, ge=6, le=64)

    # --- Private file storage (signatures, generated PDFs) ----------------------
    # Never inside a static/public directory. Relative paths are resolved from the backend dir.
    storage_dir: str = "storage"
    signature_max_bytes: int = Field(default=512 * 1024, ge=10_000)

    # --- Login rate limiting ---------------------------------------------
    # After `login_max_attempts` failures (per username and per client IP) within the window the
    # key is locked for the window; every further lockout doubles the wait, up to the maximum.
    # With simple passwords this budget (5 guesses, then minutes of waiting) is the main defence.
    login_max_attempts: int = Field(default=5, ge=1)
    login_window_seconds: int = Field(default=300, ge=1)
    login_lockout_max_seconds: int = Field(default=900, ge=1)
    # Client IP behind a proxy is resolved by Uvicorn (--proxy-headers --forwarded-allow-ips), never
    # by the app from X-Forwarded-For. See deploy/entrypoint.sh and docker-compose.prod.yml.

    # --- Built frontend (production) -------------------------------------------
    # Directory of the Vite build (index.html + assets/). When set, the API process also serves
    # the single-page app on the same origin, so cookies/CSRF need no cross-site setup. Leave
    # empty in development (Vite dev server proxies /api instead).
    frontend_dist: str | None = None

    # --- Seed accounts (used only by `python -m app.seed`) -------------------
    # Usernames and passwords come from the environment; there are no defaults.
    seed_kitchen_username: str | None = None
    seed_kitchen_password: SecretStr | None = Field(default=None)
    seed_rosh_haayin_username: str | None = None
    seed_rosh_haayin_password: SecretStr | None = Field(default=None)
    seed_ramat_hasharon_username: str | None = None
    seed_ramat_hasharon_password: SecretStr | None = Field(default=None)

    @model_validator(mode="after")
    def _production_must_be_safe(self) -> "Settings":
        """Fail fast instead of running production with insecure cookies or open CORS."""
        if self.app_env == "production":
            if self.cookie_secure is False:
                raise ValueError("COOKIE_SECURE=false is not allowed when APP_ENV=production")
            bad = [o for o in self.cors_origin_list if o == "*" or not o.startswith("https://")]
            if bad:
                raise ValueError(f"CORS_ORIGINS must be https:// origins in production, got: {bad}")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def cookie_secure_effective(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.app_env != "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment

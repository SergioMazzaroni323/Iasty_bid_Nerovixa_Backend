from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "change-me-in-production-use-openssl-rand-hex-32"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Iasty Bid API"
    secret_key: str = DEFAULT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    database_url: str = "sqlite:///./iasty_bid.db"

    frontend_url: str = "http://localhost:5173"

    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_refresh_token: str = ""
    gmail_sender_email: str = ""

    verification_token_expire_hours: int = 24
    reset_token_expire_hours: int = 1

    admin_email: str = "hoyosnohor@gmail.com"

    # Extra admin account created on startup if it doesn't exist (password is only used at creation).
    # Override both in the deployment environment; leave SEED_ADMIN_EMAIL empty to disable.
    seed_admin_email: str = "admin@email.com"
    seed_admin_password: str = "Victor_123!"


settings = Settings()

if settings.secret_key == DEFAULT_SECRET_KEY and not settings.database_url.startswith("sqlite"):
    raise RuntimeError(
        "SECRET_KEY is not set. Generate one (e.g. `openssl rand -hex 32`) and set it in the environment."
    )

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration, read from environment variables / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./gtmdj.db"
    app_secret: str = "dev-insecure-change-me"  # signs OAuth state
    token_enc_key: str = ""  # Fernet key for OAuth tokens at rest
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Supabase auth. If supabase_jwt_secret is set, HS256 is used; otherwise JWKS.
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"

    # Google / Gmail
    google_client_id: str = ""
    google_client_secret: str = ""

    # Instagram API with Instagram Login
    instagram_app_id: str = ""
    instagram_app_secret: str = ""
    meta_webhook_verify_token: str = ""
    instagram_graph_version: str = "v23.0"

    # Anthropic
    anthropic_model: str = "claude-opus-5-5"

    # Agent behavior
    follow_up_after_days: int = 4
    gmail_backfill_query: str = "newer_than:30d -in:chats -category:promotions -category:social"
    gmail_backfill_max: int = 100

    @property
    def gmail_redirect_uri(self) -> str:
        return f"{self.backend_url}/connections/gmail/callback"

    @property
    def instagram_redirect_uri(self) -> str:
        return f"{self.backend_url}/connections/instagram/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()

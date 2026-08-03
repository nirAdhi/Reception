from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration, read from environment / .env.

    Field names map to env vars case-insensitively (e.g. `database_url` ← DATABASE_URL).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # development | production. Production enforces stricter config (see validate()).
    environment: str = "development"

    # Database
    database_url: str = "postgresql+psycopg2://medireception:medireception@db:5432/medireception"

    # Auth / JWT
    jwt_secret: str = "change-me-to-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24

    # Demo seed
    seed_demo: bool = True
    demo_clinic_name: str = "Smile Dental Clinic"
    demo_user_email: str = "admin@smile.clinic"
    demo_user_password: str = "changeme123"

    # CORS
    cors_origins: str = "*"

    # Optional Google Sheets sync
    google_sheet_id: str = ""
    google_sheet_tab: str = "Calls"
    google_service_account_key_file: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def sheets_enabled(self) -> bool:
        return bool(self.google_sheet_id and self.google_service_account_key_file)

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod"}

    _WEAK_SECRETS = {"", "change-me-to-a-long-random-secret", "demo-secret-key-not-for-prod"}

    def validate(self) -> list[str]:
        """Return a list of fatal misconfigurations. Enforced only in production."""
        errors: list[str] = []
        if not self.is_production:
            return errors
        if self.jwt_secret in self._WEAK_SECRETS or len(self.jwt_secret) < 32:
            errors.append("JWT_SECRET must be a strong (>=32 char) secret in production.")
        if self.seed_demo:
            errors.append("SEED_DEMO must be false in production (it creates a known admin login).")
        if "*" in self.cors_origin_list:
            errors.append("CORS_ORIGINS must list explicit origins in production, not '*'.")
        if self.database_url.startswith("sqlite"):
            errors.append("DATABASE_URL must point at PostgreSQL in production, not SQLite.")
        return errors


settings = Settings()

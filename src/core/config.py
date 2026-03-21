from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    # Application
    APP_NAME: str = "atlas-text-service"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Database
    DATABASE_URL: PostgresDsn
    DATABASE_POOL_SIZE: int = 5
    DATABASE_POOL_MAX_OVERFLOW: int = 10

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_TTL_SECONDS: int = 86400  # 24 hours

    # External API — metaphorpsum
    METAPHORPSUM_URL: str = "http://metaphorpsum.com/paragraphs/1/50"
    METAPHORPSUM_TIMEOUT_SECONDS: float = 30.0

    # External API — dictionaryapi.dev
    DICTIONARY_API_BASE_URL: str = "https://api.dictionaryapi.dev/api/v2/entries/en"
    DICTIONARY_API_TIMEOUT_SECONDS: float = 10.0

    # Retry config
    HTTP_RETRY_MAX_ATTEMPTS: int = 3
    HTTP_RETRY_WAIT_MIN_SECONDS: float = 1.0
    HTTP_RETRY_WAIT_MAX_SECONDS: float = 10.0

    # Business logic
    TOP_WORDS_COUNT: int = 10
    SEARCH_DEFAULT_PAGE_SIZE: int = 20
    SEARCH_MAX_PAGE_SIZE: int = 100


settings = Settings()

"""Settings, read from the environment or from the project's .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

OPENAI_URL = "https://api.openai.com/v1"
PROJECT_ROOT = Path(__file__).resolve().parents[3]

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ModelPrice(BaseModel):
    input: float = Field(ge=0)
    output: float = Field(ge=0)
    cache_read: float | None = Field(default=None, ge=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_ignore_empty=True,
        extra="ignore",
        # If a setting is wrong, the reason is printed at the start. It must not contain the value, or its neighbours.
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "Ops Assistant"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"
    secret_key: SecretStr = Field(min_length=32)
    public_url: str = "http://localhost:3020"
    cookie_secure: bool = False
    # How many reverse proxies in front of the API append to X-Forwarded-For.
    trusted_proxy_hops: int = 0

    # Database: the application role and, for migrations only, the owner. The addresses contain passwords.
    database_url: str = Field(repr=False)
    migration_database_url: str | None = Field(default=None, repr=False)
    db_pool_size: int = 10
    db_max_overflow: int = 10

    redis_url: str = Field(default="redis://localhost:6379/0", repr=False)

    # Signing in
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_days: int = 14
    # Two tabs can refresh with the same cookie at the same moment. Within this
    # window a token that was just replaced is accepted, and not treated as stolen.
    refresh_reuse_grace_seconds: int = 20
    invitation_ttl_days: int = 7
    password_reset_ttl_hours: int = 24
    login_attempts_per_5_minutes: int = 10

    # Language model. Which model, effort and prompt the assistant uses is configured
    # in the admin area; these are the connections and the defaults.
    llm_provider: Literal["auto", "anthropic", "openai", "demo"] = "auto"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-6"
    anthropic_base_url: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-6.3-astra"
    openai_base_url: str | None = None
    # A model in the cloud that is silent for this long will not answer anymore.
    llm_timeout_seconds: float = 120
    # The longest that one answer may take, with all its steps.
    answer_timeout_seconds: float = Field(default=600, gt=0)
    # Conversations longer than this are refused; the person is asked to start a new one.
    context_limit_tokens: int = 150_000
    messages_per_minute: int = 20
    # US dollars per million tokens, for models that app/services/pricing.py does not know:
    # {"my-model": {"input": 1, "output": 4, "cache_read": 0.1}}
    model_prices: dict[str, ModelPrice] = {}

    # Embeddings. The vector column has a fixed width; see app/models/knowledge.py.
    embedding_provider: Literal["local", "openai"] = "local"
    embedding_local_model: str = "BAAI/bge-small-en-v1.5"
    embedding_openai_model: str = "text-embedding-3-small"
    embedding_cache_dir: Path = PROJECT_ROOT / "backend" / "data" / "models"
    # Processors for the local model. Without a number, it takes all there are.
    embedding_threads: int | None = Field(default=None, ge=1)

    # Voice. "auto" takes OpenAI if it has a key, then the self-hosted service if it
    # answers, and otherwise the speech functions of the browser.
    voice_stt: Literal["auto", "openai", "local", "browser"] = "auto"
    voice_tts: Literal["auto", "openai", "elevenlabs", "local", "browser"] = "auto"
    # A server with OpenAI-compatible /v1/audio endpoints, such as the one in speech/.
    speech_url: str = "http://localhost:8021"
    speech_api_key: SecretStr | None = None
    speech_stt_model: str = "whisper"
    speech_tts_model: str = "pocket-tts"
    speech_tts_voice: str = "anna"
    # What that server listens with. Those that end with ".en" only know English.
    whisper_model: str = "small.en"
    openai_stt_model: str = "gpt-transcribe"
    openai_tts_model: str = "gpt-realtime-2.1-mini"
    openai_tts_voice: str = "marin"
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_model: str = "eleven_v4_turbo"
    elevenlabs_voice: str | None = None
    # A pause this long ends what somebody is saying in continuous mode.
    voice_pause_ms: int = 700
    voice_max_utterance_seconds: int = 60
    voice_idle_minutes: int = 10

    # Files
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: Path = PROJECT_ROOT / "backend" / "data" / "uploads"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "auto"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    max_upload_mb: int = 25

    # Workflows
    # In total, from looking up the host to the first line of the answer.
    webhook_timeout_seconds: float = Field(default=10, gt=0, le=60)
    workflow_step_attempts: int = 4
    # Only for local testing: lets webhook steps reach localhost and private networks.
    webhook_allow_private_hosts: bool = False

    # For the accounts of the invented company; see "python -m app.cli seed-demo".
    demo_password: SecretStr | None = None

    # Monitoring
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.0

    @property
    def asks_openai(self) -> bool:
        """Whether OPENAI_API_KEY belongs to OpenAI. With OPENAI_BASE_URL, it belongs to the server found there."""
        host = urlsplit(self.openai_base_url or OPENAI_URL).hostname or ""
        return f".{host}".endswith(".api.openai.com")

    @property
    def whisper_is_english(self) -> bool:
        return self.whisper_model.endswith(".en")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @model_validator(mode="after")
    def _check_combinations(self) -> Self:
        missing = {
            "STORAGE_BACKEND=s3 needs S3_BUCKET": self.storage_backend == "s3" and not self.s3_bucket,
            "EMBEDDING_PROVIDER=openai needs OPENAI_API_KEY": (
                self.embedding_provider == "openai" and not self.openai_api_key
            ),
            "VOICE_STT=openai needs OPENAI_API_KEY": self.voice_stt == "openai" and not self.openai_api_key,
            "VOICE_TTS=openai needs OPENAI_API_KEY": self.voice_tts == "openai" and not self.openai_api_key,
            "VOICE_TTS=elevenlabs needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE": (
                self.voice_tts == "elevenlabs" and not (self.elevenlabs_api_key and self.elevenlabs_voice)
            ),
        }
        if self.is_production:
            missing |= {
                "COOKIE_SECURE must be true in production": not self.cookie_secure,
                "PUBLIC_URL must be an https:// address in production": not self.public_url.startswith("https://"),
                "WEBHOOK_ALLOW_PRIVATE_HOSTS must be off in production": self.webhook_allow_private_hosts,
                "REDIS_URL needs a password in production": not urlsplit(self.redis_url).password,
            }
        if problems := [message for message, wrong in missing.items() if wrong]:
            raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

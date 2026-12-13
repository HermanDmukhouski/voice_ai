import os
from dataclasses import dataclass
from pathlib import Path


def project_root() -> Path:
    override = os.environ.get("APP_ROOT")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2]


@dataclass(slots=True, frozen=True)
class Settings:
    database_url: str
    openai_api_key: str
    secret_key: str
    transcription_model: str
    chat_model: str
    audio_dir: Path
    templates_dir: Path
    static_dir: Path
    migrations_dir: Path
    max_audio_bytes: int
    db_pool_size: int
    db_max_overflow: int
    statement_timeout_ms: int
    transcription_concurrency: int
    chat_concurrency: int
    stale_minutes: int
    app_name: str
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        root = project_root()
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL",
                "postgresql+asyncpg://voice:voice@localhost:5432/voice",
            ),
            openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
            secret_key=os.environ.get("SECRET_KEY", "dev-only-change-me"),
            transcription_model=os.environ.get("TRANSCRIPTION_MODEL", "gpt-transcribe"),
            chat_model=os.environ.get("CHAT_MODEL", "gpt-6.1-terra"),
            audio_dir=Path(os.environ.get("AUDIO_DIR", str(root / "data" / "audio"))),
            templates_dir=Path(os.environ.get("TEMPLATES_DIR", str(root / "templates"))),
            static_dir=Path(os.environ.get("STATIC_DIR", str(root / "static"))),
            migrations_dir=Path(os.environ.get("MIGRATIONS_DIR", str(root / "migrations"))),
            max_audio_bytes=_integer("MAX_AUDIO_BYTES", 20 * 1024 * 1024),
            db_pool_size=_integer("DB_POOL_SIZE", 10),
            db_max_overflow=_integer("DB_MAX_OVERFLOW", 10),
            statement_timeout_ms=_integer("STATEMENT_TIMEOUT_MS", 5000),
            transcription_concurrency=_integer("TRANSCRIPTION_CONCURRENCY", 4),
            chat_concurrency=_integer("CHAT_CONCURRENCY", 16),
            stale_minutes=_integer("STALE_MINUTES", 15),
            app_name=os.environ.get("APP_NAME", "voice-notes"),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )


def _integer(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)

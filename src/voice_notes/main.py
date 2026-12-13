import logging

from fastapi import FastAPI

from voice_notes.config import Settings
from voice_notes.logging_setup import configure_logging
from voice_notes.presentation.app import create_app
from voice_notes.wiring import build_runtime


log = logging.getLogger(__name__)


def build_app() -> FastAPI:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    if settings.secret_key == "dev-only-change-me":
        log.warning("SECRET_KEY is the local default")
    runtime = build_runtime(settings)
    return create_app(
        settings=settings,
        uow_factory=runtime.uow_factory,
        storage=runtime.storage,
        notes=runtime.notes,
        chats=runtime.chats,
        migrate=runtime.migrate,
        shutdown=runtime.shutdown,
    )


app = build_app()

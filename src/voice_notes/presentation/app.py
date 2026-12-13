from collections.abc import AsyncIterator
from collections.abc import Awaitable
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from voice_notes.application.chat import ChatService
from voice_notes.application.notes import NoteService
from voice_notes.application.ports import AudioStore
from voice_notes.application.ports import UnitOfWork
from voice_notes.config import Settings
from voice_notes.domain.text import note_title
from voice_notes.presentation.cookies import NewUserCookieMiddleware
from voice_notes.presentation.routes import STATUS_LABELS
from voice_notes.presentation.routes import install_handlers
from voice_notes.presentation.routes import router


def create_app(
    settings: Settings,
    uow_factory: Callable[[], UnitOfWork],
    storage: AudioStore,
    notes: NoteService,
    chats: ChatService,
    migrate: Callable[[], Awaitable[None]] | None = None,
    shutdown: Callable[[], Awaitable[None]] | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if migrate is not None:
            await migrate()
        yield
        if shutdown is not None:
            await shutdown()

    app = FastAPI(title="Голосовые заметки", lifespan=lifespan)
    app.state.settings = settings
    app.state.uow_factory = uow_factory
    app.state.storage = storage
    app.state.notes = notes
    app.state.chats = chats
    templates = Jinja2Templates(directory=str(settings.templates_dir))
    templates.env.globals["note_title"] = note_title
    templates.env.globals["status_labels"] = STATUS_LABELS
    app.state.templates = templates
    install_handlers(app)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")
    app.add_middleware(NewUserCookieMiddleware)
    return app

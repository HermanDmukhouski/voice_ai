from collections.abc import Callable
from dataclasses import dataclass

from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import async_sessionmaker

from voice_notes.application.chat import ChatService
from voice_notes.application.notes import NoteService
from voice_notes.config import Settings
from voice_notes.infrastructure.db import apply_migrations
from voice_notes.infrastructure.db import make_engine
from voice_notes.infrastructure.openai_chat import OpenAIAnswerer
from voice_notes.infrastructure.openai_speech import OpenAITranscriber
from voice_notes.infrastructure.storage import LocalAudioStore
from voice_notes.infrastructure.uow import SqlUnitOfWork


@dataclass(slots=True)
class Runtime:
    settings: Settings
    engine: AsyncEngine
    uow_factory: Callable[[], SqlUnitOfWork]
    storage: LocalAudioStore
    transcriber: OpenAITranscriber
    notes: NoteService
    chats: ChatService
    client: AsyncOpenAI

    async def migrate(self) -> None:
        await apply_migrations(self.engine, self.settings.migrations_dir)

    async def shutdown(self) -> None:
        await self.engine.dispose()
        await self.client.close()


def build_runtime(settings: Settings) -> Runtime:
    engine = make_engine(settings)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    def uow_factory() -> SqlUnitOfWork:
        return SqlUnitOfWork(session_factory)

    client = AsyncOpenAI(
        api_key=settings.openai_api_key or "not-set",
        timeout=120.0,
        max_retries=2,
    )
    storage = LocalAudioStore(settings.audio_dir)
    return Runtime(
        settings=settings,
        engine=engine,
        uow_factory=uow_factory,
        storage=storage,
        transcriber=OpenAITranscriber(client, settings.openai_api_key, settings.transcription_model),
        notes=NoteService(uow_factory, storage, settings.max_audio_bytes),
        chats=ChatService(
            uow_factory,
            OpenAIAnswerer(client, settings.openai_api_key, settings.chat_model, settings.chat_concurrency),
        ),
        client=client,
    )

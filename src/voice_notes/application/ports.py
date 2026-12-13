from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from voice_notes.domain.entities import ChatMessage
from voice_notes.domain.entities import Conversation
from voice_notes.domain.entities import Note
from voice_notes.domain.entities import NoteContext
from voice_notes.domain.entities import TranscriptionClaim


class NoteRepository(Protocol):
    async def add(self, note: Note) -> Note: ...

    async def get(self, user_id: UUID, note_id: UUID) -> Note | None: ...

    async def list_recent(self, user_id: UUID, limit: int) -> list[Note]: ...

    async def update_body(self, user_id: UUID, note_id: UUID, body: str) -> Note | None: ...

    async def search(self, user_id: UUID, query: str, limit: int) -> list[Note]: ...

    async def claim(self, stale_minutes: int) -> TranscriptionClaim | None: ...

    async def mark_ready(
        self,
        note_id: UUID,
        lock_token: UUID,
        raw: str,
        language: str | None,
        model: str,
    ) -> bool: ...

    async def mark_failed(self, note_id: UUID, lock_token: UUID, error: str) -> bool: ...

    async def requeue(self, user_id: UUID, note_id: UUID) -> Note | None: ...


class ChatRepository(Protocol):
    async def add(self, conversation: Conversation) -> Conversation: ...

    async def get(self, user_id: UUID, conversation_id: UUID) -> Conversation | None: ...

    async def list_recent(self, user_id: UUID, limit: int) -> list[Conversation]: ...

    async def add_message(self, message: ChatMessage) -> ChatMessage: ...

    async def list_messages(self, conversation_id: UUID, limit: int) -> list[ChatMessage]: ...

    async def touch(self, conversation_id: UUID, title: str) -> None: ...


class UserRepository(Protocol):
    async def add(self, user_id: UUID, created_at: datetime) -> None: ...

    async def ping(self) -> None: ...


class UnitOfWork(Protocol):
    notes: NoteRepository
    chats: ChatRepository
    users: UserRepository

    async def __aenter__(self) -> "UnitOfWork": ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: object,
    ) -> None: ...


class AudioStore(Protocol):
    async def save(self, key: str, data: bytes) -> None: ...

    async def read(self, key: str) -> bytes: ...

    def path(self, key: str) -> str: ...

    async def delete(self, key: str) -> None: ...


@dataclass(slots=True, frozen=True)
class Transcript:
    text: str
    language: str | None
    model: str


class Transcriber(Protocol):
    async def transcribe(self, *, data: bytes, filename: str, mime: str) -> Transcript: ...


@dataclass(slots=True, frozen=True)
class Answer:
    text: str
    note_ids: tuple[UUID, ...]


class Answerer(Protocol):
    async def answer(
        self,
        *,
        question: str,
        notes: Sequence[NoteContext],
        history: Sequence[tuple[str, str]],
    ) -> Answer: ...

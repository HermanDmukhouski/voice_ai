from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


NoteStatus = str


@dataclass(slots=True, frozen=True)
class Note:
    id: UUID
    user_id: UUID
    status: NoteStatus
    audio_key: str
    audio_mime: str
    transcript_raw: str | None
    body: str
    language: str | None
    transcript_model: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(slots=True, frozen=True)
class TranscriptionClaim:
    note_id: UUID
    lock_token: UUID
    audio_key: str
    audio_mime: str


@dataclass(slots=True, frozen=True)
class NoteContext:
    id: UUID
    title: str
    body: str


@dataclass(slots=True, frozen=True)
class Citation:
    note_id: UUID
    title: str
    excerpt: str


@dataclass(slots=True, frozen=True)
class Conversation:
    id: UUID
    user_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


@dataclass(slots=True, frozen=True)
class ChatMessage:
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    citations: tuple[Citation, ...]
    created_at: datetime

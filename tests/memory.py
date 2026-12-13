import re
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
from datetime import UTC
from datetime import datetime
from datetime import timedelta
from uuid import UUID
from uuid import uuid4

from voice_notes.domain.entities import ChatMessage
from voice_notes.domain.entities import Conversation
from voice_notes.domain.entities import Note
from voice_notes.domain.entities import TranscriptionClaim


@dataclass
class MemoryDB:
    users: set[UUID] = field(default_factory=set)
    notes: dict[UUID, Note] = field(default_factory=dict)
    locks: dict[UUID, UUID | None] = field(default_factory=dict)
    conversations: dict[UUID, Conversation] = field(default_factory=dict)
    messages: list[ChatMessage] = field(default_factory=list)


class MemoryNotes:
    def __init__(self, db: MemoryDB) -> None:
        self._db = db

    async def add(self, note: Note) -> Note:
        self._db.notes[note.id] = note
        self._db.locks[note.id] = None
        return note

    async def get(self, user_id: UUID, note_id: UUID) -> Note | None:
        note = self._db.notes.get(note_id)
        if note is None or note.user_id != user_id:
            return None
        return note

    async def list_recent(self, user_id: UUID, limit: int) -> list[Note]:
        owned = [note for note in self._db.notes.values() if note.user_id == user_id]
        owned.sort(key=lambda note: (note.created_at, note.id), reverse=True)
        return owned[:limit]

    async def update_body(self, user_id: UUID, note_id: UUID, body: str) -> Note | None:
        note = await self.get(user_id, note_id)
        if note is None or note.status != "ready":
            return None
        updated = replace(note, body=body, updated_at=datetime.now(UTC))
        self._db.notes[note_id] = updated
        return updated

    async def search(self, user_id: UUID, query: str, limit: int) -> list[Note]:
        tokens = [token.lower() for token in re.split(r"\W+", query) if len(token) >= 4]
        hits: list[Note] = []
        for note in self._db.notes.values():
            if note.user_id != user_id or note.status != "ready":
                continue
            haystack = note.body.lower()
            if tokens and any(token in haystack for token in tokens):
                hits.append(note)
            elif not tokens and query.lower() in haystack:
                hits.append(note)
        return hits[:limit]

    async def claim(self, stale_minutes: int) -> TranscriptionClaim | None:
        cutoff = datetime.now(UTC) - timedelta(minutes=stale_minutes)
        candidates: list[Note] = []
        for note in self._db.notes.values():
            stale = note.status == "processing" and note.updated_at < cutoff
            if note.status == "queued" or stale:
                candidates.append(note)
        if not candidates:
            return None
        candidates.sort(key=lambda note: note.created_at)
        chosen = candidates[0]
        token = uuid4()
        self._db.locks[chosen.id] = token
        self._db.notes[chosen.id] = replace(
            chosen,
            status="processing",
            error=None,
            updated_at=datetime.now(UTC),
        )
        return TranscriptionClaim(
            note_id=chosen.id,
            lock_token=token,
            audio_key=chosen.audio_key,
            audio_mime=chosen.audio_mime,
        )

    async def mark_ready(
        self,
        note_id: UUID,
        lock_token: UUID,
        raw: str,
        language: str | None,
        model: str,
    ) -> bool:
        note = self._db.notes.get(note_id)
        if note is None or note.status != "processing" or self._db.locks.get(note_id) != lock_token:
            return False
        body = raw if note.body == "" else note.body
        self._db.notes[note_id] = replace(
            note,
            status="ready",
            transcript_raw=raw,
            body=body,
            language=language,
            transcript_model=model,
            error=None,
            updated_at=datetime.now(UTC),
        )
        return True

    async def mark_failed(self, note_id: UUID, lock_token: UUID, error: str) -> bool:
        note = self._db.notes.get(note_id)
        if note is None or note.status != "processing" or self._db.locks.get(note_id) != lock_token:
            return False
        self._db.notes[note_id] = replace(
            note,
            status="failed",
            error=error,
            updated_at=datetime.now(UTC),
        )
        return True

    async def requeue(self, user_id: UUID, note_id: UUID) -> Note | None:
        note = await self.get(user_id, note_id)
        if note is None or note.status != "failed":
            return None
        updated = replace(note, status="queued", error=None, updated_at=datetime.now(UTC))
        self._db.notes[note_id] = updated
        self._db.locks[note_id] = None
        return updated


class MemoryChats:
    def __init__(self, db: MemoryDB) -> None:
        self._db = db

    async def add(self, conversation: Conversation) -> Conversation:
        self._db.conversations[conversation.id] = conversation
        return conversation

    async def get(self, user_id: UUID, conversation_id: UUID) -> Conversation | None:
        conversation = self._db.conversations.get(conversation_id)
        if conversation is None or conversation.user_id != user_id:
            return None
        return conversation

    async def list_recent(self, user_id: UUID, limit: int) -> list[Conversation]:
        owned = [item for item in self._db.conversations.values() if item.user_id == user_id]
        owned.sort(key=lambda item: (item.updated_at, item.id), reverse=True)
        return owned[:limit]

    async def add_message(self, message: ChatMessage) -> ChatMessage:
        self._db.messages.append(message)
        return message

    async def list_messages(self, conversation_id: UUID, limit: int) -> list[ChatMessage]:
        owned = [item for item in self._db.messages if item.conversation_id == conversation_id]
        return owned[-limit:]

    async def touch(self, conversation_id: UUID, title: str) -> None:
        conversation = self._db.conversations.get(conversation_id)
        if conversation is None:
            return
        self._db.conversations[conversation_id] = replace(
            conversation,
            title=title,
            updated_at=datetime.now(UTC),
        )


class MemoryUsers:
    def __init__(self, db: MemoryDB) -> None:
        self._db = db

    async def add(self, user_id: UUID, created_at: datetime) -> None:
        self._db.users.add(user_id)

    async def ping(self) -> None:
        return None


class MemoryUnitOfWork:
    def __init__(self, db: MemoryDB) -> None:
        self.notes = MemoryNotes(db)
        self.chats = MemoryChats(db)
        self.users = MemoryUsers(db)

    async def __aenter__(self) -> "MemoryUnitOfWork":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: object,
    ) -> None:
        return None

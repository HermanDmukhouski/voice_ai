import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from voice_notes.domain.entities import ChatMessage
from voice_notes.domain.entities import Citation
from voice_notes.domain.entities import Conversation
from voice_notes.domain.entities import Note
from voice_notes.domain.entities import TranscriptionClaim
from voice_notes.domain.text import ilike_pattern


_NOTE_COLUMNS = (
    "id, user_id, status, audio_key, audio_mime, transcript_raw, body, "
    "language, transcript_model, error, created_at, updated_at"
)

UPDATE_BODY_SQL = f"""
UPDATE notes
SET body = :body,
    updated_at = now()
WHERE id = :id
  AND user_id = :user_id
  AND status = 'ready'
RETURNING {_NOTE_COLUMNS}
"""

MARK_READY_SQL = f"""
UPDATE notes
SET status = 'ready',
    transcript_raw = :raw,
    body = CASE WHEN body = '' THEN :raw ELSE body END,
    language = :language,
    transcript_model = :model,
    error = NULL,
    updated_at = now()
WHERE id = :id
  AND lock_token = :token
  AND status = 'processing'
RETURNING {_NOTE_COLUMNS}
"""

SEARCH_SQL = f"""
WITH ru AS (
    SELECT to_tsquery(
        'simple',
        (
            SELECT string_agg(lexeme, ' | ')
            FROM unnest(to_tsvector('russian', :q)) AS lex(lexeme, positions, weights)
            WHERE lexeme ~ '^[^&|!():*<>]+$'
        )
    ) AS query
),
en AS (
    SELECT to_tsquery(
        'simple',
        (
            SELECT string_agg(lexeme, ' | ')
            FROM unnest(to_tsvector('english', :q)) AS lex(lexeme, positions, weights)
            WHERE lexeme ~ '^[^&|!():*<>]+$'
        )
    ) AS query
)
SELECT {_NOTE_COLUMNS},
       (
           CASE WHEN ru.query IS NULL THEN 0 ELSE ts_rank_cd(notes.search_ru, ru.query) END
           + CASE WHEN en.query IS NULL THEN 0 ELSE ts_rank_cd(notes.search_en, en.query) END
       ) AS rank
FROM notes
CROSS JOIN ru
CROSS JOIN en
WHERE notes.user_id = :user_id
  AND notes.status = 'ready'
  AND (
        (ru.query IS NOT NULL AND notes.search_ru @@ ru.query)
        OR (en.query IS NOT NULL AND notes.search_en @@ en.query)
  )
ORDER BY rank DESC, notes.created_at DESC
LIMIT :limit
"""

FALLBACK_SQL = f"""
SELECT {_NOTE_COLUMNS}
FROM notes
WHERE user_id = :user_id
  AND status = 'ready'
  AND body <> ''
  AND body ILIKE :pattern
ORDER BY created_at DESC
LIMIT :limit
"""

CLAIM_SQL = """
WITH candidate AS (
    SELECT id
    FROM notes
    WHERE status = 'queued'
       OR (
            status = 'processing'
            AND updated_at < now() - make_interval(mins => :stale_minutes)
       )
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
UPDATE notes
SET status = 'processing',
    lock_token = :token,
    error = NULL,
    updated_at = now()
FROM candidate
WHERE notes.id = candidate.id
RETURNING notes.id, notes.lock_token, notes.audio_key, notes.audio_mime
"""


class SqlNotes:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, note: Note) -> Note:
        result = await self._session.execute(
            text(
                f"""
                INSERT INTO notes (
                    id, user_id, status, audio_key, audio_mime, transcript_raw, body,
                    language, transcript_model, error, created_at, updated_at
                ) VALUES (
                    :id, :user_id, :status, :audio_key, :audio_mime, :transcript_raw, :body,
                    :language, :transcript_model, :error, now(), now()
                )
                RETURNING {_NOTE_COLUMNS}
                """
            ),
            {
                "id": note.id,
                "user_id": note.user_id,
                "status": note.status,
                "audio_key": note.audio_key,
                "audio_mime": note.audio_mime,
                "transcript_raw": note.transcript_raw,
                "body": note.body,
                "language": note.language,
                "transcript_model": note.transcript_model,
                "error": note.error,
            },
        )
        return _note(result.mappings().one())

    async def get(self, user_id: UUID, note_id: UUID) -> Note | None:
        result = await self._session.execute(
            text(
                f"""
                SELECT {_NOTE_COLUMNS}
                FROM notes
                WHERE id = :id AND user_id = :user_id
                """
            ),
            {"id": note_id, "user_id": user_id},
        )
        row = result.mappings().first()
        if row is None:
            return None
        return _note(row)

    async def list_recent(self, user_id: UUID, limit: int) -> list[Note]:
        result = await self._session.execute(
            text(
                f"""
                SELECT {_NOTE_COLUMNS}
                FROM notes
                WHERE user_id = :user_id
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
                """
            ),
            {"user_id": user_id, "limit": limit},
        )
        return [_note(row) for row in result.mappings().all()]

    async def update_body(self, user_id: UUID, note_id: UUID, body: str) -> Note | None:
        result = await self._session.execute(
            text(UPDATE_BODY_SQL),
            {"id": note_id, "user_id": user_id, "body": body},
        )
        row = result.mappings().first()
        if row is None:
            return None
        return _note(row)

    async def search(self, user_id: UUID, query: str, limit: int) -> list[Note]:
        cleaned = query.strip()[:500]
        if not cleaned:
            return []
        result = await self._session.execute(
            text(SEARCH_SQL),
            {"user_id": user_id, "q": cleaned, "limit": limit},
        )
        rows = result.mappings().all()
        if rows:
            return [_note(row) for row in rows]
        pattern = ilike_pattern(cleaned)
        if pattern is None:
            return []
        fallback = await self._session.execute(
            text(FALLBACK_SQL),
            {"user_id": user_id, "pattern": pattern, "limit": limit},
        )
        return [_note(row) for row in fallback.mappings().all()]

    async def claim(self, stale_minutes: int) -> TranscriptionClaim | None:
        result = await self._session.execute(
            text(CLAIM_SQL),
            {"token": uuid4(), "stale_minutes": stale_minutes},
        )
        row = result.mappings().first()
        if row is None:
            return None
        return TranscriptionClaim(
            note_id=_uuid(row["id"]),
            lock_token=_uuid(row["lock_token"]),
            audio_key=str(row["audio_key"]),
            audio_mime=str(row["audio_mime"]),
        )

    async def mark_ready(
        self,
        note_id: UUID,
        lock_token: UUID,
        raw: str,
        language: str | None,
        model: str,
    ) -> bool:
        result = await self._session.execute(
            text(MARK_READY_SQL),
            {
                "id": note_id,
                "token": lock_token,
                "raw": raw,
                "language": language,
                "model": model,
            },
        )
        return result.first() is not None

    async def mark_failed(self, note_id: UUID, lock_token: UUID, error: str) -> bool:
        result = await self._session.execute(
            text(
                """
                UPDATE notes
                SET status = 'failed',
                    error = :error,
                    updated_at = now()
                WHERE id = :id
                  AND lock_token = :token
                  AND status = 'processing'
                RETURNING id
                """
            ),
            {"id": note_id, "token": lock_token, "error": error},
        )
        return result.first() is not None

    async def requeue(self, user_id: UUID, note_id: UUID) -> Note | None:
        result = await self._session.execute(
            text(
                f"""
                UPDATE notes
                SET status = 'queued',
                    error = NULL,
                    lock_token = NULL,
                    updated_at = now()
                WHERE id = :id
                  AND user_id = :user_id
                  AND status = 'failed'
                RETURNING {_NOTE_COLUMNS}
                """
            ),
            {"id": note_id, "user_id": user_id},
        )
        row = result.mappings().first()
        if row is None:
            return None
        return _note(row)


class SqlChats:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, conversation: Conversation) -> Conversation:
        result = await self._session.execute(
            text(
                """
                INSERT INTO conversations (id, user_id, title, created_at, updated_at)
                VALUES (:id, :user_id, :title, now(), now())
                RETURNING id, user_id, title, created_at, updated_at
                """
            ),
            {"id": conversation.id, "user_id": conversation.user_id, "title": conversation.title},
        )
        return _conversation(result.mappings().one())

    async def get(self, user_id: UUID, conversation_id: UUID) -> Conversation | None:
        result = await self._session.execute(
            text(
                """
                SELECT id, user_id, title, created_at, updated_at
                FROM conversations
                WHERE id = :id AND user_id = :user_id
                """
            ),
            {"id": conversation_id, "user_id": user_id},
        )
        row = result.mappings().first()
        if row is None:
            return None
        return _conversation(row)

    async def list_recent(self, user_id: UUID, limit: int) -> list[Conversation]:
        result = await self._session.execute(
            text(
                """
                SELECT id, user_id, title, created_at, updated_at
                FROM conversations
                WHERE user_id = :user_id
                ORDER BY updated_at DESC, id DESC
                LIMIT :limit
                """
            ),
            {"user_id": user_id, "limit": limit},
        )
        return [_conversation(row) for row in result.mappings().all()]

    async def add_message(self, message: ChatMessage) -> ChatMessage:
        result = await self._session.execute(
            text(
                """
                INSERT INTO messages (id, conversation_id, role, content, citations, created_at)
                VALUES (:id, :conversation_id, :role, :content, CAST(:citations AS jsonb), now())
                RETURNING id, conversation_id, role, content, citations, created_at
                """
            ),
            {
                "id": message.id,
                "conversation_id": message.conversation_id,
                "role": message.role,
                "content": message.content,
                "citations": _dump_citations(message.citations),
            },
        )
        return _message(result.mappings().one())

    async def list_messages(self, conversation_id: UUID, limit: int) -> list[ChatMessage]:
        result = await self._session.execute(
            text(
                """
                SELECT id, conversation_id, role, content, citations, created_at
                FROM (
                    SELECT id, conversation_id, role, content, citations, created_at
                    FROM messages
                    WHERE conversation_id = :conversation_id
                    ORDER BY created_at DESC, id DESC
                    LIMIT :limit
                ) recent
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"conversation_id": conversation_id, "limit": limit},
        )
        return [_message(row) for row in result.mappings().all()]

    async def touch(self, conversation_id: UUID, title: str) -> None:
        await self._session.execute(
            text(
                """
                UPDATE conversations
                SET title = :title,
                    updated_at = now()
                WHERE id = :id
                """
            ),
            {"id": conversation_id, "title": title},
        )


class SqlUsers:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, user_id: UUID, created_at: datetime) -> None:
        await self._session.execute(
            text(
                """
                INSERT INTO users (id, created_at)
                VALUES (:id, :created_at)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": user_id, "created_at": created_at},
        )

    async def ping(self) -> None:
        await self._session.execute(text("SELECT 1"))


def _note(row: Mapping[str, Any]) -> Note:
    return Note(
        id=_uuid(row["id"]),
        user_id=_uuid(row["user_id"]),
        status=str(row["status"]),
        audio_key=str(row["audio_key"]),
        audio_mime=str(row["audio_mime"]),
        transcript_raw=_opt_str(row["transcript_raw"]),
        body=str(row["body"]),
        language=_opt_str(row["language"]),
        transcript_model=_opt_str(row["transcript_model"]),
        error=_opt_str(row["error"]),
        created_at=_dt(row["created_at"]),
        updated_at=_dt(row["updated_at"]),
    )


def _conversation(row: Mapping[str, Any]) -> Conversation:
    return Conversation(
        id=_uuid(row["id"]),
        user_id=_uuid(row["user_id"]),
        title=str(row["title"]),
        created_at=_dt(row["created_at"]),
        updated_at=_dt(row["updated_at"]),
    )


def _message(row: Mapping[str, Any]) -> ChatMessage:
    return ChatMessage(
        id=_uuid(row["id"]),
        conversation_id=_uuid(row["conversation_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        citations=_citations(row["citations"]),
        created_at=_dt(row["created_at"]),
    )


def _citations(value: object) -> tuple[Citation, ...]:
    if isinstance(value, str):
        data = json.loads(value)
    elif isinstance(value, list):
        data = value
    else:
        data = []
    items: list[Citation] = []
    for raw in data:
        if not isinstance(raw, dict):
            continue
        try:
            note_id = UUID(str(raw["note_id"]))
        except (KeyError, ValueError):
            continue
        title = raw.get("title")
        excerpt = raw.get("excerpt")
        items.append(
            Citation(
                note_id=note_id,
                title=title if isinstance(title, str) else "",
                excerpt=excerpt if isinstance(excerpt, str) else "",
            )
        )
    return tuple(items)


def _dump_citations(citations: tuple[Citation, ...]) -> str:
    return json.dumps(
        [
            {"note_id": str(item.note_id), "title": item.title, "excerpt": item.excerpt}
            for item in citations
        ],
        ensure_ascii=False,
    )


def _uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def _dt(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("expected datetime")
    return value


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)

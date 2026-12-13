from collections.abc import Callable
from datetime import UTC
from datetime import datetime
from uuid import UUID
from uuid import uuid4

from voice_notes.application.audio import extension_for
from voice_notes.application.audio import resolve_mime
from voice_notes.application.ports import AudioStore
from voice_notes.application.ports import UnitOfWork
from voice_notes.domain.entities import Note
from voice_notes.domain.errors import Conflict
from voice_notes.domain.errors import NotFound
from voice_notes.domain.errors import ValidationError


class NoteService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: AudioStore,
        max_bytes: int,
    ) -> None:
        self._uow = uow_factory
        self._storage = storage
        self._max_bytes = max_bytes

    async def create(
        self,
        user_id: UUID,
        data: bytes,
        content_type: str | None,
        filename: str | None,
    ) -> Note:
        if not data:
            raise ValidationError("Пустая запись")
        if len(data) > self._max_bytes:
            raise ValidationError("Файл больше допустимого размера")
        mime = resolve_mime(content_type, filename)
        if mime is None:
            raise ValidationError("Неподдерживаемый формат аудио")
        note_id = uuid4()
        key = f"{note_id}.{extension_for(mime)}"
        now = datetime.now(UTC)
        note = Note(
            id=note_id,
            user_id=user_id,
            status="queued",
            audio_key=key,
            audio_mime=mime,
            transcript_raw=None,
            body="",
            language=None,
            transcript_model=None,
            error=None,
            created_at=now,
            updated_at=now,
        )
        await self._storage.save(key, data)
        try:
            async with self._uow() as uow:
                return await uow.notes.add(note)
        except Exception:
            await self._storage.delete(key)
            raise

    async def get(self, user_id: UUID, note_id: UUID) -> Note:
        async with self._uow() as uow:
            note = await uow.notes.get(user_id, note_id)
        if note is None:
            raise NotFound("Заметка не найдена")
        return note

    async def list_recent(self, user_id: UUID, limit: int = 50) -> list[Note]:
        bounded = max(1, min(limit, 50))
        async with self._uow() as uow:
            return await uow.notes.list_recent(user_id, bounded)

    async def edit(self, user_id: UUID, note_id: UUID, body: str) -> Note:
        async with self._uow() as uow:
            updated = await uow.notes.update_body(user_id, note_id, body)
            if updated is not None:
                return updated
            existing = await uow.notes.get(user_id, note_id)
        if existing is None:
            raise NotFound("Заметка не найдена")
        raise Conflict("Текст можно править после расшифровки")

    async def retry(self, user_id: UUID, note_id: UUID) -> Note:
        async with self._uow() as uow:
            updated = await uow.notes.requeue(user_id, note_id)
            if updated is not None:
                return updated
            existing = await uow.notes.get(user_id, note_id)
        if existing is None:
            raise NotFound("Заметка не найдена")
        raise Conflict("Повторить можно только неудачную расшифровку")

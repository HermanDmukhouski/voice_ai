from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC
from datetime import datetime
from uuid import UUID
from uuid import uuid4

from voice_notes.application.ports import Answerer
from voice_notes.application.ports import UnitOfWork
from voice_notes.domain.entities import ChatMessage
from voice_notes.domain.entities import Conversation
from voice_notes.domain.entities import NoteContext
from voice_notes.domain.errors import NotFound
from voice_notes.domain.errors import ValidationError
from voice_notes.domain.text import citations_for
from voice_notes.domain.text import clip_notes
from voice_notes.domain.text import not_found_message
from voice_notes.domain.text import note_title
from voice_notes.domain.text import search_query


@dataclass(slots=True, frozen=True)
class AskResult:
    user_message: ChatMessage
    assistant_message: ChatMessage


class ChatService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], answerer: Answerer) -> None:
        self._uow = uow_factory
        self._answerer = answerer

    async def create(self, user_id: UUID) -> Conversation:
        now = datetime.now(UTC)
        conversation = Conversation(
            id=uuid4(),
            user_id=user_id,
            title="Новый чат",
            created_at=now,
            updated_at=now,
        )
        async with self._uow() as uow:
            return await uow.chats.add(conversation)

    async def list_recent(self, user_id: UUID, limit: int = 20) -> list[Conversation]:
        bounded = max(1, min(limit, 20))
        async with self._uow() as uow:
            return await uow.chats.list_recent(user_id, bounded)

    async def get(self, user_id: UUID, conversation_id: UUID) -> Conversation:
        async with self._uow() as uow:
            conversation = await uow.chats.get(user_id, conversation_id)
        if conversation is None:
            raise NotFound("Чат не найден")
        return conversation

    async def messages(self, user_id: UUID, conversation_id: UUID, limit: int = 30) -> list[ChatMessage]:
        await self.get(user_id, conversation_id)
        bounded = max(1, min(limit, 50))
        async with self._uow() as uow:
            return await uow.chats.list_messages(conversation_id, bounded)

    async def ask(self, user_id: UUID, conversation_id: UUID, question: str) -> AskResult:
        cleaned = question.strip()
        if not cleaned:
            raise ValidationError("Пустой вопрос")
        if len(cleaned) > 4000:
            raise ValidationError("Слишком длинный вопрос")
        async with self._uow() as uow:
            conversation = await uow.chats.get(user_id, conversation_id)
            if conversation is None:
                raise NotFound("Чат не найден")
            history = await uow.chats.list_messages(conversation_id, limit=12)
            prior = tuple((item.role, item.content[:2000]) for item in history)
            hits = await uow.notes.search(user_id, search_query(cleaned, prior), limit=8)
            contexts = tuple(
                NoteContext(id=note.id, title=note_title(note.body, note.created_at), body=note.body)
                for note in hits
            )
            clipped = clip_notes(contexts)
            full_bodies = {note.id: note.body for note in hits}
            title = conversation.title
        if clipped:
            answer = await self._answerer.answer(question=cleaned, notes=clipped, history=prior)
            text = answer.text.strip() or not_found_message(cleaned)
            citations = citations_for(answer.note_ids, clipped, full_bodies, cleaned)
        else:
            text = not_found_message(cleaned)
            citations = ()
        now = datetime.now(UTC)
        user_message = ChatMessage(
            id=uuid4(),
            conversation_id=conversation_id,
            role="user",
            content=cleaned,
            citations=(),
            created_at=now,
        )
        assistant_message = ChatMessage(
            id=uuid4(),
            conversation_id=conversation_id,
            role="assistant",
            content=text,
            citations=citations,
            created_at=now,
        )
        stored_title = title
        if title == "Новый чат":
            stored_title = cleaned[:60]
        async with self._uow() as uow:
            stored_user = await uow.chats.add_message(user_message)
            stored_assistant = await uow.chats.add_message(assistant_message)
            await uow.chats.touch(conversation_id, stored_title)
        return AskResult(user_message=stored_user, assistant_message=stored_assistant)

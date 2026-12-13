from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import httpx
from httpx import ASGITransport

from voice_notes.application.chat import ChatService
from voice_notes.application.notes import NoteService
from voice_notes.application.ports import Answer
from voice_notes.application.transcription import claim_and_finish
from voice_notes.config import Settings
from voice_notes.domain.entities import NoteContext
from voice_notes.infrastructure.storage import LocalAudioStore
from voice_notes.presentation.app import create_app
from tests.memory import MemoryDB
from tests.memory import MemoryUnitOfWork


RAW = "  сырьё про отпуск\n"


class RecordingAnswerer:
    def __init__(self) -> None:
        self.seen: list[tuple[NoteContext, ...]] = []

    async def answer(
        self,
        *,
        question: str,
        notes: Sequence[NoteContext],
        history: Sequence[tuple[str, str]],
    ) -> Answer:
        self.seen.append(tuple(notes))
        extra = uuid4()
        return Answer(text="Нашёл в заметке.", note_ids=(notes[0].id, extra))


class FixedTranscriber:
    async def transcribe(self, *, data: bytes, filename: str, mime: str) -> object:
        from voice_notes.application.ports import Transcript

        return Transcript(text=RAW, language="ru", model="gpt-transcribe")


def _app(tmp_path: Path, answerer: RecordingAnswerer) -> tuple[object, MemoryDB, LocalAudioStore]:
    settings = Settings.from_env()
    database = MemoryDB()
    storage = LocalAudioStore(tmp_path)

    def factory() -> MemoryUnitOfWork:
        return MemoryUnitOfWork(database)

    notes = NoteService(factory, storage, settings.max_audio_bytes)
    chats = ChatService(factory, answerer)
    app = create_app(settings, factory, storage, notes, chats)
    return app, database, storage


async def test_chat_answers_from_the_edited_text_and_keeps_the_raw_transcript(tmp_path: Path) -> None:
    answerer = RecordingAnswerer()
    app, database, storage = _app(tmp_path, answerer)
    transcriber = FixedTranscriber()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        home = await client.get("/")
        assert home.status_code == 200
        assert "Запись" in home.text

        created = await client.post(
            "/api/notes",
            files={"audio": ("note.webm", b"fake-audio", "audio/webm")},
        )
        assert created.status_code == 202
        note_id = created.json()["id"]
        assert created.json()["transcript_raw"] is None
        assert created.json()["status"] == "queued"

        too_early = await client.patch(f"/api/notes/{note_id}", json={"body": "рано"})
        assert too_early.status_code == 409

        assert await claim_and_finish(lambda: MemoryUnitOfWork(database), storage, transcriber, 15)

        fresh = await client.get(f"/api/notes/{note_id}")
        assert fresh.status_code == 200
        assert fresh.json()["transcript_raw"] == RAW
        assert fresh.json()["body"] == RAW
        assert fresh.json()["transcript_model"] == "gpt-transcribe"

        page = await client.get(f"/notes/{note_id}")
        assert page.status_code == 200
        assert "сырьё про отпуск" in page.text
        assert "Исходная расшифровка" in page.text

        edited = "поездка в мае, отпуск"
        saved = await client.patch(f"/api/notes/{note_id}", json={"body": edited})
        assert saved.status_code == 200
        assert saved.json()["body"] == edited
        assert saved.json()["transcript_raw"] == RAW

        conversation = await client.post("/api/conversations")
        assert conversation.status_code == 201
        conversation_id = conversation.json()["id"]
        asked = await client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"content": "что я говорил про отпуск"},
        )
        assert asked.status_code == 200
        payload = asked.json()
        assert payload["assistant"]["content"] == "Нашёл в заметке."
        citations = payload["assistant"]["citations"]
        assert len(citations) == 1
        assert citations[0]["note_id"] == note_id
        assert "отпуск" in citations[0]["excerpt"]
        assert answerer.seen[0][0].body == edited
        assert "сырьё" not in answerer.seen[0][0].body

        missed = await client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"content": "zzzzzzzz qqqqqqqq wwwwwwww vvvvvvvv uuuuuuuu tttttttt"},
        )
        assert missed.status_code == 200
        assert missed.json()["assistant"]["content"].startswith("Nothing")
        assert missed.json()["assistant"]["citations"] == []
        assert len(answerer.seen) == 1

import logging
from datetime import UTC
from datetime import datetime
from typing import Annotated
from typing import Any
from uuid import UUID
from uuid import uuid4

from fastapi import APIRouter
from fastapi import FastAPI
from fastapi import File
from fastapi import Request
from fastapi import UploadFile
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse
from fastapi.responses import JSONResponse
from fastapi.responses import RedirectResponse
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from voice_notes.config import Settings
from voice_notes.domain.entities import ChatMessage
from voice_notes.domain.entities import Note
from voice_notes.domain.errors import Conflict
from voice_notes.domain.errors import NotFound
from voice_notes.domain.errors import UpstreamError
from voice_notes.domain.errors import ValidationError
from voice_notes.domain.text import note_title
from voice_notes.presentation.cookies import COOKIE
from voice_notes.presentation.cookies import cookie_header
from voice_notes.presentation.cookies import read_user


log = logging.getLogger(__name__)

STATUS_LABELS: dict[str, str] = {
    "queued": "в очереди",
    "processing": "распознаётся",
    "ready": "готово",
    "failed": "ошибка",
}

router = APIRouter()


class EditIn(BaseModel):
    body: str


class AskIn(BaseModel):
    content: str


class CitationOut(BaseModel):
    note_id: UUID
    title: str
    excerpt: str


class NoteOut(BaseModel):
    id: UUID
    status: str
    body: str
    transcript_raw: str | None
    language: str | None
    transcript_model: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime
    title: str


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    citations: list[CitationOut]
    created_at: datetime


class AskOut(BaseModel):
    user: MessageOut
    assistant: MessageOut


def install_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFound, _handle_not_found)
    app.add_exception_handler(Conflict, _handle_conflict)
    app.add_exception_handler(ValidationError, _handle_validation)
    app.add_exception_handler(UpstreamError, _handle_upstream)


async def _handle_not_found(request: Request, exc: Exception) -> Response:
    return _error(request, 404, str(exc))


async def _handle_conflict(request: Request, exc: Exception) -> Response:
    return _error(request, 409, str(exc))


async def _handle_validation(request: Request, exc: Exception) -> Response:
    return _error(request, 400, str(exc))


async def _handle_upstream(request: Request, exc: Exception) -> Response:
    return _error(request, 503, str(exc))


def _error(request: Request, status: int, message: str) -> Response:
    if request.url.path.startswith("/api") or request.url.path in {"/health", "/ready"}:
        return JSONResponse({"detail": message}, status_code=status)
    safe = (
        message.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    body = (
        "<!DOCTYPE html><html lang=\"ru\"><meta charset=\"utf-8\">"
        f"<body><p>{safe}</p><p><a href=\"/\">К заметкам</a></p></body></html>"
    )
    return HTMLResponse(body, status_code=status)


async def current_user(request: Request) -> UUID:
    settings: Settings = request.app.state.settings
    raw = request.cookies.get(COOKIE)
    if raw:
        found = read_user(raw, settings.secret_key)
        if found is not None:
            return found
    user_id = uuid4()
    async with request.app.state.uow_factory() as uow:
        await uow.users.add(user_id, datetime.now(UTC))
    request.scope["vn_set_cookie"] = cookie_header(user_id, settings.secret_key)
    return user_id


def _page(request: Request, name: str, context: dict[str, Any]) -> Response:
    templates: Jinja2Templates = request.app.state.templates
    return templates.TemplateResponse(request=request, name=name, context=context)


def _note_out(note: Note) -> NoteOut:
    return NoteOut(
        id=note.id,
        status=note.status,
        body=note.body,
        transcript_raw=note.transcript_raw,
        language=note.language,
        transcript_model=note.transcript_model,
        error=note.error,
        created_at=note.created_at,
        updated_at=note.updated_at,
        title=note_title(note.body, note.created_at),
    )


def _message_out(message: ChatMessage) -> MessageOut:
    return MessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        citations=[
            CitationOut(note_id=item.note_id, title=item.title, excerpt=item.excerpt)
            for item in message.citations
        ],
        created_at=message.created_at,
    )


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    try:
        async with request.app.state.uow_factory() as uow:
            await uow.users.ping()
    except Exception:
        log.warning("readiness check failed")
        return JSONResponse({"status": "down"}, status_code=503)
    return JSONResponse({"status": "ok"})


@router.get("/")
async def home(request: Request) -> Response:
    user_id = await current_user(request)
    notes = await request.app.state.notes.list_recent(user_id)
    return _page(request, "index.html", {"notes": notes})


@router.get("/notes/{note_id}")
async def note_page(note_id: UUID, request: Request) -> Response:
    user_id = await current_user(request)
    note = await request.app.state.notes.get(user_id, note_id)
    return _page(request, "note.html", {"note": note})


@router.get("/chat")
async def chat_index(request: Request) -> Response:
    user_id = await current_user(request)
    conversations = await request.app.state.chats.list_recent(user_id, limit=1)
    if conversations:
        return RedirectResponse(url=f"/chat/{conversations[0].id}", status_code=303)
    return _page(request, "chat.html", {"conversation": None, "conversations": [], "messages": []})


@router.post("/chat")
async def chat_create(request: Request) -> Response:
    user_id = await current_user(request)
    conversation = await request.app.state.chats.create(user_id)
    return RedirectResponse(url=f"/chat/{conversation.id}", status_code=303)


@router.get("/chat/{conversation_id}")
async def chat_page(conversation_id: UUID, request: Request) -> Response:
    user_id = await current_user(request)
    conversation = await request.app.state.chats.get(user_id, conversation_id)
    messages = await request.app.state.chats.messages(user_id, conversation_id)
    conversations = await request.app.state.chats.list_recent(user_id)
    return _page(
        request,
        "chat.html",
        {"conversation": conversation, "conversations": conversations, "messages": messages},
    )


@router.post("/api/notes", response_model=NoteOut, status_code=202)
async def create_note(request: Request, audio: Annotated[UploadFile, File()]) -> NoteOut:
    user_id = await current_user(request)
    settings: Settings = request.app.state.settings
    data = await _read_upload(audio, settings.max_audio_bytes)
    note = await request.app.state.notes.create(user_id, data, audio.content_type, audio.filename)
    return _note_out(note)


@router.get("/api/notes/{note_id}", response_model=NoteOut)
async def get_note(note_id: UUID, request: Request) -> NoteOut:
    user_id = await current_user(request)
    note = await request.app.state.notes.get(user_id, note_id)
    return _note_out(note)


@router.patch("/api/notes/{note_id}", response_model=NoteOut)
async def edit_note(note_id: UUID, payload: EditIn, request: Request) -> NoteOut:
    user_id = await current_user(request)
    note = await request.app.state.notes.edit(user_id, note_id, payload.body)
    return _note_out(note)


@router.post("/api/notes/{note_id}/retry", response_model=NoteOut)
async def retry_note(note_id: UUID, request: Request) -> NoteOut:
    user_id = await current_user(request)
    note = await request.app.state.notes.retry(user_id, note_id)
    return _note_out(note)


@router.get("/api/notes/{note_id}/audio")
async def note_audio(note_id: UUID, request: Request) -> FileResponse:
    user_id = await current_user(request)
    note = await request.app.state.notes.get(user_id, note_id)
    try:
        path = request.app.state.storage.path(note.audio_key)
    except FileNotFoundError as exc:
        raise NotFound("Аудиофайл не найден") from exc
    return FileResponse(path, media_type=note.audio_mime, content_disposition_type="inline")


@router.post("/api/conversations")
async def create_conversation(request: Request) -> JSONResponse:
    user_id = await current_user(request)
    conversation = await request.app.state.chats.create(user_id)
    return JSONResponse(
        {"id": str(conversation.id), "title": conversation.title},
        status_code=201,
    )


@router.post("/api/conversations/{conversation_id}/messages", response_model=AskOut)
async def ask(conversation_id: UUID, payload: AskIn, request: Request) -> AskOut:
    user_id = await current_user(request)
    result = await request.app.state.chats.ask(user_id, conversation_id, payload.content)
    return AskOut(user=_message_out(result.user_message), assistant=_message_out(result.assistant_message))


async def _read_upload(upload: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ValidationError("Файл больше допустимого размера")
        chunks.append(chunk)
    return b"".join(chunks)

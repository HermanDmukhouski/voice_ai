import re
from collections.abc import Sequence
from datetime import UTC
from datetime import datetime
from uuid import UUID

from voice_notes.domain.entities import Citation
from voice_notes.domain.entities import NoteContext


_TOKEN = re.compile(r"\W+", re.UNICODE)


def note_title(body: str, created_at: datetime) -> str:
    stripped = body.strip()
    if not stripped:
        moment = created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)
        return f"Заметка {moment.astimezone(UTC).strftime('%d.%m.%Y %H:%M')}"
    line = stripped.splitlines()[0].strip()
    if len(line) <= 80:
        return line
    return f"{line[:79].rstrip()}…"


def excerpt_for(body: str, query: str, limit: int = 280) -> str:
    compact = body.strip()
    if len(compact) <= limit:
        return compact
    lower = compact.lower()
    at = -1
    for token in _tokens(query, minimum=4):
        at = lower.find(token.lower())
        if at >= 0:
            break
    if at < 0:
        return f"{compact[:limit].rstrip()}…"
    start = max(0, at - limit // 3)
    end = min(len(compact), start + limit)
    chunk = compact[start:end].strip()
    if start > 0:
        chunk = f"…{chunk}"
    if end < len(compact):
        chunk = f"{chunk}…"
    return chunk


def clip_notes(notes: Sequence[NoteContext], budget: int = 24000) -> tuple[NoteContext, ...]:
    kept: list[NoteContext] = []
    used = 0
    per_note = 6000
    for note in notes:
        if used >= budget:
            break
        body = note.body[:per_note]
        room = budget - used
        if len(body) > room:
            body = body[:room]
        if body == "" and note.body != "":
            break
        kept.append(NoteContext(id=note.id, title=note.title, body=body))
        used += len(body)
    return tuple(kept)


def accepted_note_ids(requested: Sequence[UUID], allowed: set[UUID]) -> tuple[UUID, ...]:
    seen: set[UUID] = set()
    ordered: list[UUID] = []
    for note_id in requested:
        if note_id in allowed and note_id not in seen:
            seen.add(note_id)
            ordered.append(note_id)
    return tuple(ordered)


def citations_for(
    note_ids: Sequence[UUID],
    contexts: Sequence[NoteContext],
    full_bodies: dict[UUID, str],
    query: str,
) -> tuple[Citation, ...]:
    by_id = {item.id: item for item in contexts}
    allowed = set(by_id)
    citations: list[Citation] = []
    for note_id in accepted_note_ids(note_ids, allowed):
        context = by_id[note_id]
        citations.append(
            Citation(
                note_id=note_id,
                title=context.title,
                excerpt=excerpt_for(full_bodies.get(note_id, context.body), query),
            )
        )
    return tuple(citations)


def search_query(question: str, history: Sequence[tuple[str, str]]) -> str:
    words = question.split()
    if len(words) > 5:
        return question
    previous = next((content for role, content in reversed(history) if role == "user"), None)
    if previous is None:
        return question
    return f"{previous} {question}"


def not_found_message(question: str) -> str:
    cyrillic = sum(1 for char in question if "а" <= char.lower() <= "я" or char.lower() == "ё")
    latin = sum(1 for char in question if "a" <= char.lower() <= "z")
    if cyrillic >= latin:
        return "В заметках не нашлось ничего по этому вопросу."
    return "Nothing in your notes matches this question."


def ilike_pattern(query: str) -> str | None:
    tokens = [token for token in _tokens(query, minimum=4)]
    if not tokens:
        return None
    token = max(tokens, key=len)[:80]
    safe = token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{safe}%"


def render_note_block(note: NoteContext) -> str:
    body = note.body.replace(">>>", "›››")
    return f"[id: {note.id}]\ntitle: {note.title}\ntext:\n<<<\n{body}\n>>>"


def _tokens(query: str, minimum: int) -> list[str]:
    return [token for token in _TOKEN.split(query) if len(token) >= minimum]

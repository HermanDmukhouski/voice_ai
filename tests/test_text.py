from datetime import UTC
from datetime import datetime
from uuid import uuid4

from voice_notes.domain.entities import NoteContext
from voice_notes.domain.text import accepted_note_ids
from voice_notes.domain.text import clip_notes
from voice_notes.domain.text import excerpt_for
from voice_notes.domain.text import ilike_pattern
from voice_notes.domain.text import not_found_message
from voice_notes.domain.text import note_title
from voice_notes.domain.text import search_query


def test_title_uses_first_line_and_falls_back_to_date() -> None:
    moment = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    assert note_title("  отпуск в мае\nдальше", moment) == "отпуск в мае"
    assert note_title("   ", moment) == "Заметка 13.12.2026 12:00"


def test_excerpt_centers_on_the_query_term() -> None:
    body = f"{'а' * 400} отпуск {'б' * 400}"
    excerpt = excerpt_for(body, "что я говорил про отпуск", limit=40)
    assert "отпуск" in excerpt
    assert excerpt.startswith("…")


def test_clip_notes_respects_the_budget() -> None:
    notes = (
        NoteContext(id=uuid4(), title="one", body="a" * 20),
        NoteContext(id=uuid4(), title="two", body="b" * 20),
    )
    clipped = clip_notes(notes, budget=25)
    assert len(clipped) == 2
    assert len(clipped[0].body) == 20
    assert len(clipped[1].body) == 5


def test_unknown_citation_ids_are_dropped() -> None:
    keep = uuid4()
    dropped = uuid4()
    assert accepted_note_ids((dropped, keep, keep), {keep}) == (keep,)


def test_short_follow_up_keeps_the_previous_question() -> None:
    history = (("user", "что я говорил про отпуск"), ("assistant", "про май"))
    assert search_query("а даты?", history) == "что я говорил про отпуск а даты?"
    assert search_query("расскажи подробно про весь отпуск и даты", history).startswith("расскажи")


def test_not_found_follows_the_question_language() -> None:
    assert "заметк" in not_found_message("про отпуск")
    assert not_found_message("vacation plans").startswith("Nothing")


def test_ilike_pattern_picks_the_longest_token() -> None:
    assert ilike_pattern("майский отпуск") == "%майский%"
    assert ilike_pattern("да") is None

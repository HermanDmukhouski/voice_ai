from pathlib import Path

from voice_notes.infrastructure.repositories import MARK_READY_SQL
from voice_notes.infrastructure.repositories import SEARCH_SQL
from voice_notes.infrastructure.repositories import UPDATE_BODY_SQL
from voice_notes.infrastructure.sql_split import split_sql


def test_search_vectors_follow_the_edited_body() -> None:
    sql = Path("migrations/001_init.sql").read_text(encoding="utf-8")
    assert "to_tsvector('russian', coalesce(body, ''))" in sql
    assert "to_tsvector('english', coalesce(body, ''))" in sql
    assert "to_tsvector('russian', coalesce(transcript_raw" not in sql
    assert "to_tsvector('english', coalesce(transcript_raw" not in sql


def test_edit_sql_does_not_assign_the_raw_transcript() -> None:
    assignment = UPDATE_BODY_SQL.split("RETURNING", 1)[0]
    assert "transcript_raw" not in assignment
    assert "body = :body" in assignment


def test_ready_sql_keeps_an_existing_edit() -> None:
    assert "transcript_raw = :raw" in MARK_READY_SQL
    assert "CASE WHEN body = '' THEN :raw ELSE body END" in MARK_READY_SQL


def test_search_sql_ors_russian_and_english_terms() -> None:
    assert "to_tsvector('russian', :q)" in SEARCH_SQL
    assert "to_tsvector('english', :q)" in SEARCH_SQL
    assert "string_agg(lexeme, ' | ')" in SEARCH_SQL
    assert "status = 'ready'" in SEARCH_SQL


def test_migration_splits_into_statements() -> None:
    script = Path("migrations/001_init.sql").read_text(encoding="utf-8")
    statements = split_sql(script)
    assert len(statements) >= 8
    table = next(item for item in statements if "CREATE TABLE notes" in item)
    assert "to_tsvector('russian', coalesce(body, ''))" in table
    assert "transcript_raw text" in table

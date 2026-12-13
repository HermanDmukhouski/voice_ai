from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import create_async_engine

from voice_notes.config import Settings
from voice_notes.infrastructure.sql_split import split_sql


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=5,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_use_lifo=True,
        connect_args={
            "command_timeout": 30,
            "server_settings": {
                "application_name": settings.app_name,
                "statement_timeout": str(settings.statement_timeout_ms),
            },
        },
    )


async def apply_migrations(engine: AsyncEngine, folder: Path) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(8675309)"))
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version text PRIMARY KEY, applied_at timestamptz NOT NULL)"
            )
        )
        existing = await conn.execute(text("SELECT version FROM schema_migrations"))
        done = {row[0] for row in existing}
        for path in sorted(folder.glob("*.sql")):
            if path.name in done:
                continue
            for statement in split_sql(path.read_text(encoding="utf-8")):
                await conn.execute(text(statement))
            await conn.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:version, now())"),
                {"version": path.name},
            )

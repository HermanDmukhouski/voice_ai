from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker

from voice_notes.infrastructure.repositories import SqlChats
from voice_notes.infrastructure.repositories import SqlNotes
from voice_notes.infrastructure.repositories import SqlUsers


class SqlUnitOfWork:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = factory
        self._session: AsyncSession | None = None
        self.notes: SqlNotes
        self.chats: SqlChats
        self.users: SqlUsers

    async def __aenter__(self) -> "SqlUnitOfWork":
        self._session = self._factory()
        self.notes = SqlNotes(self._session)
        self.chats = SqlChats(self._session)
        self.users = SqlUsers(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: object,
    ) -> None:
        session = self._session
        if session is None:
            return
        try:
            if exc_type is None:
                await session.commit()
            else:
                await session.rollback()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

import asyncio
import re
from pathlib import Path

from voice_notes.domain.errors import ValidationError


_KEY = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(webm|ogg|wav|mp3|mp4|m4a|flac)$"
)


class LocalAudioStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    async def save(self, key: str, data: bytes) -> None:
        path = self._target(key)
        await asyncio.to_thread(_write, path, data)

    async def read(self, key: str) -> bytes:
        path = self._target(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return await asyncio.to_thread(path.read_bytes)

    def path(self, key: str) -> str:
        path = self._target(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return str(path)

    async def delete(self, key: str) -> None:
        path = self._target(key)
        await asyncio.to_thread(path.unlink, missing_ok=True)

    def _target(self, key: str) -> Path:
        if _KEY.fullmatch(key) is None:
            raise ValidationError("Некорректный ключ аудио")
        return self._root / key


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

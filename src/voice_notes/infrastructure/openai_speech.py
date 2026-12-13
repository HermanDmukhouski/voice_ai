import io
import logging

from openai import APIError
from openai import APIStatusError
from openai import APITimeoutError
from openai import AsyncOpenAI

from voice_notes.application.ports import Transcript
from voice_notes.domain.errors import UpstreamError


log = logging.getLogger(__name__)


class OpenAITranscriber:
    def __init__(self, client: AsyncOpenAI, api_key: str, model: str) -> None:
        self._client = client
        self._api_key = api_key
        self._model = model

    async def transcribe(self, *, data: bytes, filename: str, mime: str) -> Transcript:
        if not self._api_key:
            raise UpstreamError("Не задан OPENAI_API_KEY")
        try:
            result = await self._client.audio.transcriptions.create(
                model=self._model,
                file=(filename, io.BytesIO(data), mime),
                languages=["ru", "en"],
                timeout=120.0,
            )
        except APITimeoutError as exc:
            raise UpstreamError("Распознавание не ответило вовремя") from exc
        except APIStatusError as exc:
            log.warning(
                f"transcription rejected status={exc.status_code} request_id={exc.request_id}"
            )
            raise UpstreamError("Сервис распознавания отклонил запись") from exc
        except APIError as exc:
            raise UpstreamError("Сервис распознавания недоступен") from exc
        payload = result.model_dump()
        raw = payload.get("text")
        if not isinstance(raw, str):
            raise UpstreamError("Модель не вернула текст расшифровки")
        return Transcript(text=raw, language=_language(payload.get("languages")), model=self._model)


def _language(value: object) -> str | None:
    if not isinstance(value, list):
        return None
    codes: list[str] = []
    for item in value:
        if isinstance(item, dict):
            code = item.get("code")
            if isinstance(code, str) and code:
                codes.append(code)
        elif isinstance(item, str) and item:
            codes.append(item)
    if not codes:
        return None
    return ",".join(codes)

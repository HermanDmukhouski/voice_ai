import logging
from collections.abc import Callable

from voice_notes.application.ports import AudioStore
from voice_notes.application.ports import Transcriber
from voice_notes.application.ports import UnitOfWork
from voice_notes.domain.entities import TranscriptionClaim
from voice_notes.domain.errors import UpstreamError


log = logging.getLogger(__name__)


async def claim_and_finish(
    uow_factory: Callable[[], UnitOfWork],
    storage: AudioStore,
    transcriber: Transcriber,
    stale_minutes: int,
) -> bool:
    async with uow_factory() as uow:
        claim = await uow.notes.claim(stale_minutes)
    if claim is None:
        return False
    await finish_job(claim, storage=storage, transcriber=transcriber, uow_factory=uow_factory)
    return True


async def finish_job(
    claim: TranscriptionClaim,
    *,
    storage: AudioStore,
    transcriber: Transcriber,
    uow_factory: Callable[[], UnitOfWork],
) -> None:
    try:
        data = await storage.read(claim.audio_key)
        transcript = await transcriber.transcribe(
            data=data,
            filename=claim.audio_key,
            mime=claim.audio_mime,
        )
    except Exception as exc:
        log.warning(f"transcription failed note={claim.note_id} error={type(exc).__name__}")
        async with uow_factory() as uow:
            await uow.notes.mark_failed(claim.note_id, claim.lock_token, _public_failure(exc))
        return
    async with uow_factory() as uow:
        saved = await uow.notes.mark_ready(
            claim.note_id,
            claim.lock_token,
            transcript.text,
            transcript.language,
            transcript.model,
        )
    if not saved:
        log.info(f"transcription lock lost note={claim.note_id}")
        return
    log.info(f"transcription ready note={claim.note_id} model={transcript.model}")


def _public_failure(exc: Exception) -> str:
    if isinstance(exc, UpstreamError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "Аудиофайл не найден"
    return "Не удалось расшифровать запись"

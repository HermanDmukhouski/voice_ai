import asyncio
import logging
import signal
from collections.abc import Callable

from voice_notes.application.ports import AudioStore
from voice_notes.application.ports import Transcriber
from voice_notes.application.ports import UnitOfWork
from voice_notes.application.transcription import finish_job
from voice_notes.config import Settings
from voice_notes.domain.entities import TranscriptionClaim
from voice_notes.logging_setup import configure_logging
from voice_notes.wiring import build_runtime


log = logging.getLogger(__name__)


class TranscriptionLoop:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: AudioStore,
        transcriber: Transcriber,
        concurrency: int,
        stale_minutes: int,
    ) -> None:
        self._uow = uow_factory
        self._storage = storage
        self._transcriber = transcriber
        self._concurrency = concurrency
        self._stale_minutes = stale_minutes

    async def run(self) -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:
                pass
        in_flight: set[asyncio.Task[None]] = set()

        def _done(task: asyncio.Task[None]) -> None:
            in_flight.discard(task)
            if task.cancelled():
                return
            error = task.exception()
            if error is not None:
                log.error(f"transcription task crashed error={type(error).__name__}")

        while not stop.is_set():
            while len(in_flight) < self._concurrency and not stop.is_set():
                async with self._uow() as uow:
                    claim = await uow.notes.claim(self._stale_minutes)
                if claim is None:
                    break
                task = asyncio.create_task(self._run_one(claim))
                in_flight.add(task)
                task.add_done_callback(_done)
            if stop.is_set():
                break
            if not in_flight:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=0.4)
                except TimeoutError:
                    continue
            else:
                await asyncio.wait(in_flight, timeout=0.4, return_when=asyncio.FIRST_COMPLETED)
        if in_flight:
            await asyncio.wait(in_flight, timeout=30)

    async def _run_one(self, claim: TranscriptionClaim) -> None:
        await finish_job(
            claim,
            storage=self._storage,
            transcriber=self._transcriber,
            uow_factory=self._uow,
        )


async def _main() -> None:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    runtime = build_runtime(settings)
    loop = TranscriptionLoop(
        uow_factory=runtime.uow_factory,
        storage=runtime.storage,
        transcriber=runtime.transcriber,
        concurrency=settings.transcription_concurrency,
        stale_minutes=settings.stale_minutes,
    )
    try:
        await runtime.migrate()
        await loop.run()
    finally:
        await runtime.shutdown()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()

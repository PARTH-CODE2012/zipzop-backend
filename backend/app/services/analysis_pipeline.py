"""Running an analysis job, from claim to settled.

Kept out of the Celery task for the same reason `ingest_pipeline` is: the task
owns retries and an event loop, and everything that can actually be wrong lives
here, where a test calls it directly with no broker in the way.

The shape every analysis tool shares:

    claim → download → work, publishing progress → store the result → settle

and the two failure paths that must never be confused. **A permanent failure is
a normal outcome**: unreadable media, no speech, no video track. It goes
straight to `failed`, refunds, and tells the user something they can act on.
A transient failure — S3 unreachable, the database down — is the queue's
problem, not the user's: the job goes back to `queued` with its reservation
untouched and Celery tries again.
"""

import asyncio
import json
import tempfile
import uuid
from pathlib import Path
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.logging import get_logger
from app.models import Job, JobStatus, JobTool, User
from app.repositories import job as job_repo
from app.services import color_analysis, job_events, smart_trim, storage, transcription
from app.services.credits import CreditLedger
from app.services.plans import concurrency_for

log = get_logger(__name__)

#: Contract §6.3. Over this, the result goes to S3 and `result` is null.
#: Measured on the serialised JSON, which is what the client would receive —
#: not on the object, whose Python size says nothing about the payload.
INLINE_RESULT_LIMIT_BYTES: Final = 256 * 1024


#: What the user is told when a job fails for a reason that is ours. The credits
#: have already gone back by the time they read it, and saying so is the point.
INTERNAL_FAILURE_MESSAGE: Final = "Something went wrong on our side. Your credits were returned."


class TransientFailureError(Exception):
    """Infrastructure. Worth trying again, so it must not reach the user."""


class JobUnavailableError(Exception):
    """Someone else has it, it is cancelled, or the user is at their cap.

    Not a failure — there is nothing to refund and nothing to tell anyone. The
    task returns quietly, and in the concurrency case retries later.
    """

    def __init__(self, reason: str, *, retry_in_seconds: int | None = None) -> None:
        self.reason = reason
        self.retry_in_seconds = retry_in_seconds
        super().__init__(reason)


async def run_analysis(session: AsyncSession, job_id: uuid.UUID, *, worker_id: str) -> str:
    """Do the work. Returns the job's final status.

    Never raises for bad media — that is a `failed` row with a sentence the user
    can read. Only infrastructure raises, as `TransientFailureError`.
    """
    job = await session.get(Job, job_id)
    if job is None:
        # The API commits before it enqueues, so this means the row is genuinely
        # gone — or, if the ordering is ever changed back, that we are ahead of
        # the commit. Either way the task's own retry is the right answer, and
        # `TransientFailureError` is how it asks for one.
        raise TransientFailureError(f"job {job_id} is not visible yet")

    user = await session.get(User, job.user_id)
    if user is None:
        raise JobUnavailableError("the account is gone")

    limits = concurrency_for(await _plan_code(session, job.user_id))
    limit = limits.get(job.family.value, 1)

    claimed = await job_repo.claim(session, job_id, concurrency_limit=limit, worker_id=worker_id)
    if claimed is None:
        await session.rollback()
        current = await session.get(Job, job_id)
        if current is not None and current.status is JobStatus.QUEUED:
            # Still queued means the cap turned it away, not another worker.
            # Contract §5.3: it waits for a slot, it does not error.
            raise JobUnavailableError("at the plan's concurrency cap", retry_in_seconds=15)
        raise JobUnavailableError("already claimed or no longer runnable")

    await session.commit()
    await _publish(job, JobStatus.RUNNING, 5)

    try:
        result = await _work(session, job)
    except color_analysis.AnalysisFailedError as exc:
        return await _fail(session, job, code="UNSUPPORTED_MEDIA", message=str(exc))
    except TransientFailureError:
        await job_repo.requeue(session, job.id)
        await session.commit()
        raise
    except Exception:
        # An unexpected exception is a bug, and a bug must not silently charge
        # the user for work that produced nothing.
        log.exception("job_crashed", job_id=str(job.id))
        # The user gets a sentence, not the exception. `str(exc)` of an
        # unexpected error is whatever the failing library wrote — a database
        # host, a file path, a query — and it went to the browser verbatim until
        # now. The full traceback is in the log line above, which is where a
        # bug is read.
        return await _fail(session, job, code="INTERNAL", message=INTERNAL_FAILURE_MESSAGE)

    if await job_repo.cancellation_requested(session, job.id):
        # Cancelled while we worked. The credits went back when it was
        # cancelled; finishing now would hand over the result for free.
        log.info("job_cancelled_mid_flight", job_id=str(job.id))
        return JobStatus.CANCELLED.value

    await _store_result(session, job, result)
    await session.commit()
    await _publish(job, JobStatus.SUCCEEDED, 100)
    log.info("job_succeeded", job_id=str(job.id), tool=job.tool.value)
    return JobStatus.SUCCEEDED.value


# --------------------------------------------------------------------------
# The work itself
# --------------------------------------------------------------------------


async def _work(session: AsyncSession, job: Job) -> dict[str, Any]:
    if job.tool is JobTool.COLOR_ANALYSIS:
        return await _color_analysis(session, job)
    if job.tool is JobTool.CAPTIONS:
        return await _captions(session, job)
    if job.tool is JobTool.SMART_TRIM:
        return await _smart_trim(session, job)
    raise color_analysis.AnalysisFailedError(f"{job.tool.value} is not implemented yet")


async def _fetch_media(session: AsyncSession, job: Job, workspace: Path) -> tuple[Path, int]:
    """The clip's media on local disk, and how much of it this job covers.

    The **proxy**, not the original, for every tool here. It is 480p with
    normalised audio, and none of the three questions these tools answer — what
    colour is this, what was said, where are the pauses — changes with
    resolution. On a 4K source it is the difference between seconds and minutes.
    """
    from app.models import MediaAsset

    asset_uuid = uuid.UUID(str(job.input["assetId"]).removeprefix("ast_"))
    asset = await session.get(MediaAsset, asset_uuid)
    if asset is None:
        raise color_analysis.AnalysisFailedError("That file is no longer available.")

    key = asset.proxy_key or asset.storage_key
    duration_ms = int(job.input.get("analyzedDurationMs") or asset.duration_ms or 0)

    source = workspace / "source"
    try:
        storage.download(key, str(source))
    except Exception as exc:
        raise TransientFailureError(f"could not fetch {key}") from exc
    return source, duration_ms


def _range_of(job: Job) -> tuple[int, int] | None:
    """The window the client asked for, if any. Asset time, as it was sent."""
    window = job.input.get("rangeMs")
    if not isinstance(window, dict):
        return None
    return int(window.get("startMs", 0)), int(window.get("endMs", 0))


async def _color_analysis(session: AsyncSession, job: Job) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="zipzop-analysis-") as workspace:
        source, duration_ms = await _fetch_media(session, job, Path(workspace))
        await _progress(session, job, 35)
        stats = color_analysis.sample_frames(source, duration_ms)
        await _progress(session, job, 80)

    return color_analysis.recommend(stats, preferred_look=job.input.get("preferredLook"))


async def _captions(session: AsyncSession, job: Job) -> dict[str, Any]:
    """Contract §6.2. Short keys because a 60-minute transcript is thousands of
    these objects and the field names would outweigh the data."""
    with tempfile.TemporaryDirectory(prefix="zipzop-captions-") as workspace:
        source, duration_ms = await _fetch_media(session, job, Path(workspace))
        await _progress(session, job, 15)

        # Transcription is the slowest thing phase 1 runs - minutes on a long
        # recording - so the engine reports each segment as it finishes and
        # those are mapped onto 15-90%.
        #
        # **Published to Redis only, never written to the row from here.** The
        # callback fires on the transcription thread, and a database session is
        # not safe to use from two places at once: scheduling a write back onto
        # the loop would have it interleave with whatever the main coroutine
        # does next. The socket carries the fine-grained bar; the row keeps the
        # coarse stages, which is all a client falling back to polling needs.
        loop = asyncio.get_running_loop()
        last = [15]

        def on_progress(fraction: float) -> None:
            percent = 15 + int(fraction * 75)
            if percent < last[0] + 5:
                return
            last[0] = percent
            asyncio.run_coroutine_threadsafe(
                job_events.publish(
                    user_id=job.user_id,
                    job_id=job.id,
                    tool=job.tool,
                    status=JobStatus.RUNNING,
                    progress=percent,
                    clip_id=job.input.get("clipId"),
                ),
                loop,
            )

        try:
            transcript = await asyncio.to_thread(
                transcription.transcribe,
                source,
                language=str(job.input.get("language") or "auto"),
                duration_ms=duration_ms,
                on_progress=on_progress,
            )
        except transcription.TranscriptionFailedError as exc:
            raise color_analysis.AnalysisFailedError(str(exc)) from exc

        await _progress(session, job, 90)

    words = transcript.words
    window = _range_of(job)
    if window is not None:
        start, end = window
        words = [w for w in words if w.start_ms >= start and w.end_ms <= end]

    return {
        "language": transcript.language,
        "durationMs": transcript.duration_ms,
        "wordCount": len(words),
        "words": [
            {
                "w": word.text,
                "s": word.start_ms,
                "e": word.end_ms,
                "c": word.confidence,
                "em": word.emphasis,
            }
            for word in words
        ],
    }


async def _smart_trim(session: AsyncSession, job: Job) -> dict[str, Any]:
    """Silence needs no transcript; filler, stutter and repeat do.

    A transcript that fails does **not** fail the job. Silence detection alone
    is a useful answer, and returning nothing because the speech recogniser
    stumbled would waste the credits on a result we could have given.
    """
    with tempfile.TemporaryDirectory(prefix="zipzop-trim-") as workspace:
        source, duration_ms = await _fetch_media(session, job, Path(workspace))
        await _progress(session, job, 20)

        transcript = None
        try:
            transcript = await asyncio.to_thread(
                transcription.transcribe, source, duration_ms=duration_ms
            )
        except transcription.TranscriptionFailedError as exc:
            log.info("smart_trim_without_transcript", job_id=str(job.id), reason=str(exc))
        await _progress(session, job, 75)

        strength = str(job.input.get("strength") or "medium")
        return smart_trim.analyse(
            source,
            transcript,
            strength=strength,  # type: ignore[arg-type]
            duration_ms=duration_ms,
        )


# --------------------------------------------------------------------------
# Finishing
# --------------------------------------------------------------------------


async def _store_result(session: AsyncSession, job: Job, result: dict[str, Any]) -> None:
    """Inline under 256 KB, in S3 above it — contract §6.3.

    The split is not an optimisation. A caption run on an hour of speech is
    megabytes of JSON, and putting that in a JSONB column makes every `GET
    /jobs` that touches the row pay for it.
    """
    payload = json.dumps(result, separators=(",", ":")).encode()
    if len(payload) <= INLINE_RESULT_LIMIT_BYTES:
        await job_repo.succeed(session, job.id, result=result)
        return

    key = f"results/{job.user_id}/{job.id}/result.json"
    try:
        storage.put_bytes(key, payload, "application/json")
    except Exception as exc:
        raise TransientFailureError("could not store the result") from exc
    await job_repo.succeed(session, job.id, result_key=key)


async def _fail(session: AsyncSession, job: Job, *, code: str, message: str) -> str:
    """Mark it failed and give the credits back, in one transaction.

    *"A failure on our side never costs the user anything, automatically,
    without anyone contacting support."* — §5.4. The refund reads the job's own
    reserve rows, so it returns to the buckets it took from.
    """
    await job_repo.fail(session, job.id, error_code=code, error_message=message)

    ledger = CreditLedger(session)
    locked = await ledger.lock_user(job.user_id)
    if locked is not None:
        await ledger.refund(
            user=locked,
            job_id=job.id,
            period_started_at=await job_repo.period_start_for(session, job.user_id),
            job_created_at=job.created_at,
        )
    await session.commit()
    await _publish(job, JobStatus.FAILED, job.progress, error={"code": code, "message": message})
    log.info("job_failed", job_id=str(job.id), code=code)
    return JobStatus.FAILED.value


async def _progress(session: AsyncSession, job: Job, percent: int) -> None:
    """A checkpoint, not a timer. Published at points that mean something —
    "the file is here", "the frames are read" — because a bar that advances on
    a clock is a bar that lies about what is happening."""
    await job_repo.set_progress(session, job.id, percent)
    await session.commit()
    await _publish(job, JobStatus.RUNNING, percent)


async def _publish(
    job: Job, status: JobStatus, progress: int, error: dict[str, str] | None = None
) -> None:
    await job_events.publish(
        user_id=job.user_id,
        job_id=job.id,
        tool=job.tool,
        status=status,
        progress=progress,
        clip_id=job.input.get("clipId"),
        error=error,
    )


async def _plan_code(session: AsyncSession, user_id: uuid.UUID) -> Any:
    import sqlalchemy as sa

    from app.models import PlanCode, Subscription, SubStatus

    plan = await session.scalar(
        sa.select(Subscription.plan).where(
            Subscription.user_id == user_id,
            Subscription.status.in_([SubStatus.ACTIVE, SubStatus.PAST_DUE]),
        )
    )
    return plan or PlanCode.FREE

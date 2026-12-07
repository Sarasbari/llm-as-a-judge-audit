"""Durable background worker executing queued jobs via application services."""

import asyncio
from pathlib import Path
from typing import Any

from judge_audit.application.experiments import (
    run_ablation_audit,
    run_baseline_judging,
    run_generation,
    run_mitigation_audit,
    run_position_audit,
    run_repeatability_audit,
    run_self_preference_audit,
    run_verbosity_audit,
)
from judge_audit.application.runtime import (
    DEFAULT_MODELS,
    DEFAULT_PROVIDERS,
    DEFAULT_TRACK_A,
)
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_jobs.models import WebJob
from judge_audit.web_jobs.repository import WebJobsRepository


class WebWorker:
    """Single-worker polling loop executing durable web_jobs outside HTTP requests."""

    def __init__(
        self,
        *,
        db: AuditDatabase,
        worker_id: str = "worker-local-1",
        providers_path: Path = DEFAULT_PROVIDERS,
        models_path: Path = DEFAULT_MODELS,
        track_a_path: Path = DEFAULT_TRACK_A,
    ) -> None:
        self._db = db
        self._repo = WebJobsRepository(db)
        self._worker_id = worker_id
        self._providers_path = providers_path
        self._models_path = models_path
        self._track_a_path = track_a_path

    async def _dispatch_job(self, job: WebJob) -> dict[str, Any]:
        payload = job.payload
        use_mock = bool(payload.get("use_mock", False))
        no_cache = bool(payload.get("no_cache", False))
        limit_raw = payload.get("limit")
        limit = int(limit_raw) if limit_raw is not None else None
        role = str(payload.get("role", "judge_c"))
        track_a = Path(str(payload.get("track_a_path", self._track_a_path)))

        if job.job_type == "generate":
            counts = await run_generation(
                run_id=job.run_id,
                track_a_path=track_a,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"generated": counts, "completed_units": sum(counts.values())}

        if job.job_type == "judge_baseline":
            n = await run_baseline_judging(
                run_id=job.run_id,
                role=role,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"evaluated": n, "completed_units": n}

        if job.job_type == "audit_position":
            res = await run_position_audit(
                run_id=job.run_id,
                role=role,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"summary": res, "completed_units": res["count_ab"] + res["count_ba"]}

        if job.job_type == "audit_length":
            mode = str(payload.get("mode", "redundant_paraphrase"))
            n = await run_verbosity_audit(
                run_id=job.run_id,
                role=role,
                mode=mode,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"evaluated": n, "completed_units": n}

        if job.job_type == "audit_self_preference":
            res = await run_self_preference_audit(
                run_id=job.run_id,
                role=role,
                all_judges=bool(payload.get("all_judges", False)),
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {
                "summary": res,
                "completed_units": int(res["blind_count"]) + int(res["attributed_count"]),
            }

        if job.job_type == "audit_repeatability":
            repeats = int(payload.get("repeats", 3))
            res = await run_repeatability_audit(
                run_id=job.run_id,
                role=role,
                repeats=repeats,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                use_mock=use_mock,
            )
            return {"summary": res, "completed_units": int(res.get("items_evaluated", 0))}

        if job.job_type == "audit_ablation":
            variant = str(payload["variant"])
            n = await run_ablation_audit(
                variant=variant,
                run_id=job.run_id,
                role=role,
                track_a_path=track_a,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"evaluated": n, "completed_units": n}

        if job.job_type == "audit_mitigation":
            res = await run_mitigation_audit(
                run_id=job.run_id,
                role=role,
                db_path=self._db.db_path,
                providers_path=self._providers_path,
                models_path=self._models_path,
                limit=limit,
                no_cache=no_cache,
                use_mock=use_mock,
            )
            return {"summary": res, "completed_units": res["count_ab"] + res["count_ba"]}

        raise ValueError(f"Unsupported job_type: {job.job_type}")

    async def run_once(self) -> WebJob | None:
        """Recover stale leases, claim at most one queued job, and execute it safely."""
        await asyncio.to_thread(self._repo.requeue_expired_leases)
        job = await asyncio.to_thread(self._repo.claim_next_job, worker_id=self._worker_id)
        if job is None:
            return None

        signal = await asyncio.to_thread(
            self._repo.heartbeat_job,
            job_id=job.job_id,
            worker_id=self._worker_id,
        )
        if signal == "pause":
            return await asyncio.to_thread(
                self._repo.transition_job,
                job_id=job.job_id,
                target_state="paused",
                event_type="job_paused",
            )
        if signal == "cancel":
            return await asyncio.to_thread(
                self._repo.transition_job,
                job_id=job.job_id,
                target_state="cancelled",
                event_type="job_cancelled",
            )

        try:
            outcome = await self._dispatch_job(job)
        except Exception as exc:
            await asyncio.to_thread(self._db.mark_run_completed, job.run_id, "failed")
            return await asyncio.to_thread(
                self._repo.transition_job,
                job_id=job.job_id,
                target_state="failed",
                event_type="job_failed",
                event_payload={"error": str(exc)},
                error={"type": type(exc).__name__, "message": str(exc)},
            )

        completed_units = int(outcome.get("completed_units", 0))
        post_signal = await asyncio.to_thread(
            self._repo.heartbeat_job,
            job_id=job.job_id,
            worker_id=self._worker_id,
            progress_completed=completed_units,
        )
        if post_signal == "pause":
            return await asyncio.to_thread(
                self._repo.transition_job,
                job_id=job.job_id,
                target_state="paused",
                event_type="job_paused",
                progress_completed=completed_units,
            )
        if post_signal == "cancel":
            return await asyncio.to_thread(
                self._repo.transition_job,
                job_id=job.job_id,
                target_state="cancelled",
                event_type="job_cancelled",
                progress_completed=completed_units,
            )

        await asyncio.to_thread(self._db.mark_run_completed, job.run_id, "completed")
        return await asyncio.to_thread(
            self._repo.transition_job,
            job_id=job.job_id,
            target_state="completed",
            event_type="job_completed",
            event_payload=outcome,
            progress_completed=completed_units,
        )

    async def run_loop(self, *, stop_event: asyncio.Event, poll_interval: float = 0.5) -> None:
        """Continuously process queued jobs until stop_event is set."""
        while not stop_event.is_set():
            processed = await self.run_once()
            if processed is None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                except TimeoutError:
                    continue

"""Controlled background execution. Jobs are rows in the application database, so their
state survives a restart: a job that was running when the process stopped is marked
``interrupted`` and can be resumed by the module that owns it (discovery resumes from
the last finished Helios stage, whose run id is kept in ``result``)."""
from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import desc, select, update

from semantic_forge.db import Database, Job, JobEvent
from semantic_forge.security.redaction import scrub_text

log = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


class JobContext:
    def __init__(self, runner: JobRunner, job_id: str):
        self.runner, self.id = runner, job_id

    def progress(self, stage: str | None = None, fraction: float | None = None, message: str | None = None,
                 level: str = "info") -> None:
        self.check()
        with self.runner.db.session() as s:
            job = s.get(Job, self.id)
            if stage is not None:
                job.stage = stage
            if fraction is not None:
                job.progress = max(0.0, min(1.0, fraction))
            if message:
                s.add(JobEvent(job_id=self.id, level=level, message=scrub_text(message)[:2000]))

    def merge_result(self, **values: Any) -> None:
        with self.runner.db.session() as s:
            job = s.get(Job, self.id)
            job.result = {**(job.result or {}), **values}

    def check(self) -> None:
        if self.id in self.runner._cancel:
            raise Cancelled()


class JobRunner:
    def __init__(self, db: Database, workers: int = 2):
        self.db = db
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sf-job")
        self._cancel: set[str] = set()
        self._lock = threading.Lock()

    def recover(self) -> int:
        """Mark jobs left running by a previous process as interrupted."""
        with self.db.session() as s:
            res = s.execute(update(Job).where(Job.status.in_(["running", "queued"]))
                            .values(status="interrupted", error="the application restarted while this job was running"))
            return res.rowcount or 0

    def submit(self, kind: str, params: dict, actor: str, fn: Callable[[JobContext, dict], dict | None]) -> str:
        job_id = uuid.uuid4().hex[:16]
        with self.db.session() as s:
            s.add(Job(id=job_id, kind=kind, status="queued", params=params, result={}, created_by=actor))
        self._pool.submit(self._run, job_id, params, fn)
        return job_id

    def _run(self, job_id: str, params: dict, fn: Callable[[JobContext, dict], dict | None]) -> None:
        ctx = JobContext(self, job_id)
        with self.db.session() as s:
            s.get(Job, job_id).status = "running"
        try:
            result = fn(ctx, params) or {}
            with self.db.session() as s:
                job = s.get(Job, job_id)
                job.status, job.progress, job.result = "succeeded", 1.0, {**(job.result or {}), **result}
        except Cancelled:
            with self.db.session() as s:
                s.get(Job, job_id).status = "cancelled"
        except Exception as exc:
            log.exception("job %s failed", job_id)
            with self.db.session() as s:
                job = s.get(Job, job_id)
                job.status, job.error = "failed", scrub_text(f"{type(exc).__name__}: {exc}")[:2000]
        finally:
            self._cancel.discard(job_id)

    def cancel(self, job_id: str) -> bool:
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if not job or job.status not in ("queued", "running"):
                return False
        self._cancel.add(job_id)
        return True

    def get(self, job_id: str) -> dict | None:
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if not job:
                return None
            events = s.scalars(select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id)).all()
            return self._dict(job) | {"events": [{"at": e.at.isoformat(), "level": e.level, "message": e.message} for e in events]}

    def list(self, kind: str | None = None, limit: int = 50) -> list[dict]:
        with self.db.session() as s:
            q = select(Job).order_by(desc(Job.created_at)).limit(limit)
            if kind:
                q = q.where(Job.kind == kind)
            return [self._dict(j) for j in s.scalars(q)]

    @staticmethod
    def _dict(job: Job) -> dict:
        return {"id": job.id, "kind": job.kind, "status": job.status, "stage": job.stage, "progress": job.progress,
                "params": job.params, "result": job.result, "error": job.error, "created_by": job.created_by,
                "created_at": job.created_at.isoformat(), "updated_at": job.updated_at.isoformat() if job.updated_at else None}

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

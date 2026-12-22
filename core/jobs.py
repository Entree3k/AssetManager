"""Background jobs with progress, logs, and cancellation.

Two lanes run side by side, each one job at a time:
  library  sweeps, scans, and syncs — long, touch everything
  quick    single-title downloads — never stuck behind a long sweep
"""

from __future__ import annotations

import itertools
import re
import threading
import time
import traceback
from collections import deque
from datetime import datetime
from typing import Any, Callable, Optional

_SECRET = re.compile(r"(?i)(X-Plex-Token|X-Emby-Token|api_key|token)=([^&\s]+)")

Emit = Callable[[str, Any], None]


def redact(message: str) -> str:
    return _SECRET.sub(r"\1=[redacted]", str(message))


class JobCancelled(Exception):
    pass


class Job:
    def __init__(self, job_id: int, kind: str, title: str, lane: str,
                 fn: Callable[["Job"], Any], manager: "JobManager"):
        self.id = job_id
        self.kind = kind
        self.title = title
        self.lane = lane
        self.fn = fn
        self.status = "queued"
        self.done = 0
        self.total = 0
        self.detail = "Waiting to start"
        # Consecutive parts of the job, weighted by how long each usually takes;
        # done/total is the current part's count, percent spans them all.
        self.weights = [1.0]
        self.stage_index = 0
        self.result: Any = None
        self.error: Optional[str] = None
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.finished_at: Optional[float] = None
        self.logs: deque = deque(maxlen=1500)
        self.counts = {"ok": 0, "warn": 0, "error": 0}
        self._cancel = threading.Event()
        self._manager = manager
        self._last_emit = 0.0

    # ------------------------------------------------- called by job code

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def log(self, message: str, level: str = "info") -> None:
        entry = {"job_id": self.id, "time": datetime.now().strftime("%H:%M:%S"),
                 "level": level, "message": redact(message)}
        self.logs.append(entry)
        if level in self.counts:
            self.counts[level] += 1
        self._manager.emit("log", entry)

    def progress(self, done: int, total: int) -> None:
        self.done, self.total = done, total
        if total:
            self.detail = f"{done:,} of {total:,}"
        self._changed()

    def stages(self, *weights: float) -> None:
        """Split the job into parts that fill the bar in turn, e.g. stages(1, 3)."""
        self.weights = [max(float(w), 0.0) for w in weights] or [1.0]
        self.stage_index = 0

    def stage(self, index: int, detail: Optional[str] = None) -> None:
        """Start part `index`; its count starts over, the bar does not."""
        self.stage_index = max(0, min(index, len(self.weights) - 1))
        self.done = self.total = 0
        if detail:
            self.detail = detail
        self._changed(force=True)

    @property
    def percent(self) -> Optional[float]:
        """Share of the whole job finished, or None while it cannot be told."""
        before = sum(self.weights[:self.stage_index])
        if not self.total and not before:
            return None
        part = min(self.done / self.total, 1.0) if self.total else 0.0
        whole = sum(self.weights) or 1.0
        return 100.0 * (before + self.weights[self.stage_index] * part) / whole

    def set_detail(self, detail: str) -> None:
        self.detail = detail
        self._changed(force=True)

    # ----------------------------------------------------------- internals

    def _changed(self, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - self._last_emit > 0.12 or (self.total and self.done >= self.total):
            self._last_emit = now
            self._manager.emit("job", self.snapshot())

    def snapshot(self, with_logs: bool = False) -> dict:
        data = {"id": self.id, "kind": self.kind, "title": self.title, "lane": self.lane,
                "status": self.status, "done": self.done, "total": self.total,
                "detail": self.detail, "error": self.error,
                "percent": None if self.percent is None else round(self.percent, 1), "counts": dict(self.counts),
                "created_at": self.created_at, "started_at": self.started_at,
                "finished_at": self.finished_at,
                "result": self.result if isinstance(self.result, (dict, list, int, str)) else None,
                "last_log": self.logs[-1] if self.logs else None}
        if with_logs:
            data["logs"] = list(self.logs)
        return data


class JobManager:
    LANES = ("library", "quick")

    def __init__(self, emit: Emit, keep: int = 40):
        self.emit = emit
        self._keep = keep
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._jobs: dict[int, Job] = {}
        self._queues: dict[str, deque] = {lane: deque() for lane in self.LANES}
        self._wake = {lane: threading.Event() for lane in self.LANES}
        self._running: dict[str, Optional[Job]] = {lane: None for lane in self.LANES}
        self._stopping = False
        for lane in self.LANES:
            threading.Thread(target=self._run_lane, args=(lane,), daemon=True,
                             name=f"jobs-{lane}").start()

    def submit(self, kind: str, title: str, fn: Callable[[Job], Any], lane: str = "library") -> Job:
        job = Job(next(self._ids), kind, title, lane, fn, self)
        with self._lock:
            self._jobs[job.id] = job
            self._queues[lane].append(job)
            self._trim()
        self.emit("job", job.snapshot())
        self._wake[lane].set()
        return job

    def cancel(self, job_id: int) -> bool:
        job = self._jobs.get(int(job_id))
        if job is None or job.status not in ("queued", "running"):
            return False
        job._cancel.set()
        if job.status == "queued":
            with self._lock:
                try:
                    self._queues[job.lane].remove(job)
                except ValueError:
                    pass
            self._finish(job, "cancelled")
        else:
            job.set_detail("Stopping after the current request…")
        return True

    def cancel_all(self) -> None:
        for job in self._all():
            self.cancel(job.id)

    def get(self, job_id: int) -> Optional[Job]:
        return self._jobs.get(int(job_id))

    def _all(self) -> list[Job]:
        # submit() inserts from other threads; iterating the live dict can raise.
        with self._lock:
            return list(self._jobs.values())

    def list(self) -> list[dict]:
        return [j.snapshot() for j in sorted(self._all(), key=lambda j: -j.id)]

    def active(self) -> list[Job]:
        return [j for j in self._all() if j.status in ("queued", "running")]

    def clear_finished(self) -> None:
        with self._lock:
            for job_id in [i for i, j in self._jobs.items() if j.status not in ("queued", "running")]:
                del self._jobs[job_id]
        self.emit("jobs_cleared", None)

    def shutdown(self, timeout: float = 5.0) -> None:
        self._stopping = True
        self.cancel_all()
        deadline = time.monotonic() + timeout
        for lane in self.LANES:
            self._wake[lane].set()
        while any(self._running.values()) and time.monotonic() < deadline:
            time.sleep(0.05)

    # ------------------------------------------------------------ internals

    def _trim(self) -> None:
        finished = sorted((j for j in self._jobs.values() if j.status not in ("queued", "running")),
                          key=lambda j: j.id)
        for job in finished[:-self._keep] if len(finished) > self._keep else []:
            del self._jobs[job.id]

    def _finish(self, job: Job, status: str) -> None:
        job.status = status
        job.finished_at = time.time()
        job.detail = {"done": "Finished", "failed": "Failed", "cancelled": "Stopped"}.get(status, status)
        if status == "done" and (job.counts["error"] or job.counts["warn"]):
            job.detail = "Finished with notices"
        self.emit("job", job.snapshot())

    def _run_lane(self, lane: str) -> None:
        while not self._stopping:
            with self._lock:
                job = self._queues[lane].popleft() if self._queues[lane] else None
            if job is None:
                self._wake[lane].wait()
                self._wake[lane].clear()
                continue
            self._running[lane] = job
            job.status = "running"
            job.started_at = time.time()
            job.detail = "Starting…"
            self.emit("job", job.snapshot())
            try:
                job.result = job.fn(job)
                self._finish(job, "cancelled" if job.cancelled() else "done")
            except JobCancelled:
                self._finish(job, "cancelled")
            except Exception as exc:
                job.error = redact(f"{exc}")
                job.log(f"{type(exc).__name__}: {job.error}", "error")
                job.log(redact(traceback.format_exc(limit=6)), "debug")
                self._finish(job, "cancelled" if job.cancelled() else "failed")
            finally:
                self._running[lane] = None

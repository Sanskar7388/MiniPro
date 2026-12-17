"""TaskQueue abstraction so Celery/Redis can replace the in-process worker later."""

from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable
import uuid


class TaskQueue(ABC):
    """Abstract background task queue."""

    @abstractmethod
    def enqueue(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
        """Enqueue a job and return a job_id immediately."""

    @abstractmethod
    def get_job_status(self, job_id: str) -> str:
        """Return status: QUEUED | RUNNING | COMPLETED | FAILED."""


class InProcessTaskQueue(TaskQueue):
    """ThreadPool-backed TaskQueue for local MVP execution."""

    def __init__(self, max_workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self._jobs: dict[str, Future[Any]] = {}

    def enqueue(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        fut = self._pool.submit(fn, *args, **kwargs)
        self._jobs[job_id] = fut
        return job_id

    def get_job_status(self, job_id: str) -> str:
        fut = self._jobs.get(job_id)
        if fut is None:
            return "UNKNOWN"
        if not fut.done():
            return "RUNNING"
        return "FAILED" if fut.exception() else "COMPLETED"

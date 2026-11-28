"""Runs renders in the background, one at a time.

A render takes minutes, so the API answers at once and a single worker thread does the work.
One at a time is deliberate: a render already uses every core for drawing and encoding.
"""
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict

from app.database import connect


class RenderJobs:
    def __init__(self, max_workers: int = 1, name: str = "render"):
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=name)
        self._events: Dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def submit(self, job_id: str, work: Callable[[threading.Event], None]) -> None:
        event = threading.Event()
        with self._lock:
            self._events[job_id] = event

        def run() -> None:
            try:
                work(event)
            finally:
                with self._lock:
                    self._events.pop(job_id, None)

        self._pool.submit(run)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            event = self._events.get(job_id)
        if event is not None:
            event.set()


JOBS = RenderJobs()
# A GitHub job mostly waits for GitHub, so it needs no CPU here and must not queue behind a local render.
GITHUB_JOBS = RenderJobs(max_workers=2, name="render-github")
# A batch only waits for its renders, which run in the pools above, so it needs no CPU either.
BATCH_JOBS = RenderJobs(max_workers=2, name="render-batch")


def open_connection(database_path: Path) -> sqlite3.Connection:
    """A connection for the worker thread; the request's own connection is closed when it ends."""
    return connect(database_path)

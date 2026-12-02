"""Background jobs for slow work (AI drafting), so web requests return straight away.

Jobs run on a small thread pool inside the API process. Their progress lives in MongoDB (the
record's status), so pages can poll it. If the process restarts mid-job, the record is left
"generating"; `is_stale` lets readers mark it failed so the user can try again.
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Tests set this to run jobs immediately in the calling thread.
INLINE = False
STALE_AFTER = timedelta(minutes=int(os.getenv("AI_JOB_STALE_MINUTES", "10")))
INTERRUPTED_MESSAGE = "AI drafting was interrupted before it finished. Try again."

_executor = ThreadPoolExecutor(max_workers=int(os.getenv("AI_JOB_WORKERS", "2")), thread_name_prefix="ai-job")
_pending: set[Future] = set()
_pending_lock = threading.Lock()


def new_job_id() -> str:
    return uuid.uuid4().hex


def run_in_background(name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    def run() -> None:
        try:
            fn(*args, **kwargs)
        except Exception:
            logger.exception("Background job %s failed", name)

    if INLINE:
        run()
        return
    future = _executor.submit(run)
    with _pending_lock:
        _pending.add(future)
    future.add_done_callback(_forget)


def _forget(future: Future) -> None:
    with _pending_lock:
        _pending.discard(future)


def drain(timeout: float | None = None) -> bool:
    """Wait for running jobs (on shutdown, and in tests). Returns True if all finished."""
    with _pending_lock:
        running = list(_pending)
    if not running:
        return True
    _done, not_done = wait(running, timeout=timeout)
    return not not_done


def is_stale(started_at: datetime | None, now: datetime | None = None) -> bool:
    if not isinstance(started_at, datetime):
        return True
    return (now or datetime.utcnow()) - started_at > STALE_AFTER

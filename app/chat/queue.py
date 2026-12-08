"""One worker thread answers Co-X questions, first in, first out.

Team and personal answers share the worker, so one answer runs at a time and
the rest wait their turn (spec 7). Each job is a pending reply's message id;
app.chat.service.run_answer does the work and its own timeout.
"""

import logging
import queue
import threading
import time

logger = logging.getLogger(__name__)

_jobs: "queue.Queue[int]" = queue.Queue()
_lock = threading.Lock()
_worker: threading.Thread | None = None


def submit(message_id: int) -> None:
    _ensure_worker()
    _jobs.put(message_id)


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="cox-chat-worker", daemon=True)
            _worker.start()


def _loop() -> None:
    from app.chat.service import fail_pending, run_answer

    while True:
        message_id = _jobs.get()
        try:
            run_answer(message_id)
        except Exception as error:      # keep the worker alive for the next job
            logger.warning("chat worker: job %s failed: %s", message_id, type(error).__name__)
            fail_pending(message_id)    # never leave a reply stuck on "Co-X is thinking"
        finally:
            _jobs.task_done()


def wait_idle(timeout: float = 30) -> bool:
    """True once every submitted job has finished; False if `timeout` passes first."""
    deadline = time.monotonic() + timeout
    with _jobs.all_tasks_done:
        while _jobs.unfinished_tasks:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _jobs.all_tasks_done.wait(remaining)
    return True

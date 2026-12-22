"""Run per-item work on a small thread pool with progress and prompt cancel.

All the work here waits on the network or a file share, so threads give real
speedups despite the GIL. Items are submitted lazily (a few ahead of the
workers) so pressing Stop does not leave hundreds of queued requests behind.
"""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Callable, Iterable, Iterator, Optional, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def iter_parallel(items: Iterable[T], fn: Callable[[T], R], workers: int = 4,
                  progress: Optional[Callable[[int, int], None]] = None,
                  cancelled: Optional[Callable[[], bool]] = None,
                  on_error: Optional[Callable[[T, Exception], None]] = None) -> Iterator[R]:
    """Apply fn to every item, yielding results as they complete.

    An item counts toward progress once the caller has handled its result,
    so work done on each result (index writes, logs) is part of the bar and
    100% means finished. Exceptions are passed to on_error (or re-raised when
    none is given) and do not stop the remaining items.
    """
    items = list(items)
    total = len(items)
    workers = max(1, int(workers or 1))
    done_count = 0
    if progress:
        progress(0, total)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="am-work") as pool:
        pending: dict[Future, T] = {}
        queue = iter(items)
        exhausted = False
        while True:
            while not exhausted and len(pending) < workers * 2 and not (cancelled and cancelled()):
                try:
                    item = next(queue)
                except StopIteration:
                    exhausted = True
                    break
                pending[pool.submit(fn, item)] = item
            if not pending:
                break
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                item = pending.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    if on_error is None:
                        raise
                    on_error(item, exc)
                else:
                    yield result
                done_count += 1
                if progress:
                    progress(done_count, total)
            if cancelled and cancelled():
                exhausted = True


def run_parallel(items: Iterable[T], fn: Callable[[T], R], workers: int = 4,
                 progress: Optional[Callable[[int, int], None]] = None,
                 cancelled: Optional[Callable[[], bool]] = None,
                 on_error: Optional[Callable[[T, Exception], None]] = None) -> list[R]:
    """iter_parallel collected into a list, in completion order."""
    return list(iter_parallel(items, fn, workers, progress, cancelled, on_error))

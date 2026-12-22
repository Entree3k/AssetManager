"""Progress reads 100% only when the work is finished."""

from __future__ import annotations

from core.jobs import Job
from core.parallel import iter_parallel


class _Manager:
    def emit(self, *_):
        pass


def test_items_count_once_their_results_are_handled():
    seen = []
    handled = []
    for n in iter_parallel(range(5), lambda n: n, workers=2, progress=lambda d, t: seen.append(d)):
        handled.append(n)
        assert seen[-1] == len(handled) - 1  # this result is not counted until handled
    assert seen[-1] == 5 and sorted(handled) == list(range(5))


def test_failed_items_still_count():
    errors = []

    def fn(n):
        if n == 1:
            raise ValueError("bad")
        return n

    seen = []
    out = list(iter_parallel(range(3), fn, progress=lambda d, t: seen.append(d),
                             on_error=lambda i, e: errors.append(i)))
    assert sorted(out) == [0, 2] and errors == [1] and seen[-1] == 3


def test_stages_fill_one_bar():
    job = Job(1, "scan", "Scan", "library", lambda j: None, _Manager())
    assert job.percent is None  # nothing to count yet
    job.stages(1, 3)
    job.progress(1, 1)
    assert job.percent == 25.0  # reading the server is done
    job.stage(1)
    assert job.percent == 25.0 and (job.done, job.total) == (0, 0)
    job.progress(50, 100)
    assert job.percent == 62.5
    job.progress(100, 100)
    assert job.percent == 100.0
    assert job.snapshot()["percent"] == 100.0

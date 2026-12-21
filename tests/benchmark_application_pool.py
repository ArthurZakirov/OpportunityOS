"""Simulate worker time separately from actual SQLite dispatch and contention."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import heapq
from pathlib import Path
import random
import sqlite3
import tempfile
from threading import Barrier
from time import perf_counter

from test_application_pool import dispatch, item


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory() as home:
        path = Path(home) / "pool.db"
        log = Path(home) / "log.jsonl"
        log.touch()
        db = sqlite3.connect(path)
        try:
            dispatch(db, dict(op="add", batch="demo", items=[item(i) for i in range(300)]), log)
            yield db, path, log
        finally:
            db.close()


def service_times():
    rng = random.Random(42)
    times = ([(rng.randint(45, 180), False) for _ in range(240)]
             + [(rng.randint(360, 720), False) for _ in range(30)]
             + [(rng.randint(15, 60), True) for _ in range(30)])
    rng.shuffle(times)
    return times


def simulate(size, waves):
    times = service_times()
    with fixture() as (db, _, log):
        pending, seen, now = [], set(), 0
        start = perf_counter()
        while len(seen) < len(times) or pending:
            if len(seen) < len(times) and (not waves or not pending):
                jobs = dispatch(db, dict(op="claim", batch="demo", capacity=size,
                                         target=size, slots=size-len(pending)), log)
                for job in jobs:
                    i = job["id"]
                    assert i not in seen
                    seen.add(i)
                    duration, blocked = times[i - 1]
                    dispatch(db, dict(op="tab", id=i, claim=job["claim"], tab=f"tab-{i}"))
                    heapq.heappush(pending, (now + duration, i, blocked, job))
            now, i, blocked, job = heapq.heappop(pending)
            ids = dict(id=i, claim=job["claim"])
            if blocked:
                dispatch(db, dict(op="block", **ids, checkpoint="fixture"))
            else:
                dispatch(db, dict(op="begin", **ids, tab=f"tab-{i}", url=job["url"],
                                  authorized=True), log, autonomous=True)
                dispatch(db, dict(op="receipt", **ids, evidence="synthetic receipt"))
        elapsed = perf_counter() - start
        states = [r["state"] for r in dispatch(db, {"op": "status"})]
        assert len(seen) == 300 and states.count("submitted") == 270 and states.count("blocked") == 30
        return now, elapsed


def contention(size):
    with fixture() as (_, path, log):
        ready = Barrier(size, timeout=30)

        def worker(n):
            db = sqlite3.connect(path, timeout=30)
            try:
                ready.wait()
                ids = []
                for _ in range(300 // size):
                    result = dispatch(db, dict(op="claim", capacity=size, batch="demo"), log)
                    job, = result
                    ids.append(job["id"])
                    dispatch(db, dict(op="block", id=job["id"], claim=job["claim"], checkpoint="test"))
                return ids
            finally:
                db.close()

        start = perf_counter()
        with ThreadPoolExecutor(size) as pool:
            ids = [i for group in pool.map(worker, range(size)) for i in group]
        elapsed = perf_counter() - start
        assert len(ids) == len(set(ids)) == 300
        return elapsed


if __name__ == "__main__":
    print("slots,refill_sim_s,waves_sim_s,refill_jobs_h,waves_jobs_h,refill_db_s,waves_db_s,race_s")
    for size in (1, 3, 10, 20, 100):
        refill, a = simulate(size, False)
        waves, b = simulate(size, True)
        print(f"{size},{refill},{waves},{1080000/refill:.2f},{1080000/waves:.2f},"
              f"{a:.3f},{b:.3f},{contention(size):.3f}", flush=True)

# -*- coding: utf-8 -*-
"""只打印指标：上报吞吐与峰值额外内存。"""
import time
import tracemalloc

import cases
from core import RecordDedup


def main():
    trips, _ = cases.big_trips()
    blob = cases.blob_of(trips)

    tracemalloc.start()
    box = RecordDedup()
    for i in range(0, len(blob), 4096):
        box.push(blob[i:i + 4096])
    rows = box.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    small, _ = cases.timing_trips()
    raw = cases.blob_of(small)
    t0 = time.perf_counter()
    cases.baseline_merge(small)
    t1 = time.perf_counter()
    box = RecordDedup()
    for i in range(0, len(raw), 4096):
        box.push(raw[i:i + 4096])
    box.finish()
    t2 = time.perf_counter()

    print("reports=%d rows=%d replayed=%d conflicts=%d rejected=%d"
          % (len(trips), len(rows), box.replayed, box.conflicts, box.rejected))
    print("peak_extra=%.1f KiB" % (peak / 1024.0))
    print("baseline=%.4f s  mine=%.4f s  speedup=%.1fx"
          % (t1 - t0, t2 - t1, (t1 - t0) / max(t2 - t1, 1e-9)))


if __name__ == "__main__":
    main()

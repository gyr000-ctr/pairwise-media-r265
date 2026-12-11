# -*- coding: utf-8 -*-
"""只打印指标：归并吞吐与峰值额外内存。"""
import time
import tracemalloc

import cases
from core import merge_shards


def main():
    evs = cases.big_events()
    tracemalloc.start()
    rows, rejected = merge_shards(iter(evs))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    t0 = time.perf_counter()
    cases.baseline_pool(cases.timing_events())
    t1 = time.perf_counter()
    merge_shards(cases.timing_events())
    t2 = time.perf_counter()

    print("events=%d keys=%d rejected=%d" % (len(evs), len(rows), rejected))
    print("peak_extra=%.1f KiB" % (peak / 1024.0))
    print("baseline=%.4f s  mine=%.4f s  speedup=%.1fx"
          % (t1 - t0, t2 - t1, (t1 - t0) / max(t2 - t1, 1e-9)))


if __name__ == "__main__":
    main()

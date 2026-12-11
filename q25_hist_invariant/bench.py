# -*- coding: utf-8 -*-
"""只打印指标：喂入吞吐与峰值额外内存。"""
import time
import tracemalloc

import cases
from core import OnlineHistogram


def main():
    h = OnlineHistogram(cases.edges())
    tracemalloc.start()
    rej = h.update(cases.stream_values(7, 400000))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    vals = cases.bench_values()
    t0 = time.perf_counter()
    h.update(vals)
    t1 = time.perf_counter()
    snap = h.snapshot()
    q = h.quantile(99, 100)

    print("count=%d rejected=%d" % (snap[0], rej))
    print("min=%d max=%d total=%d" % (snap[1], snap[2], snap[3]))
    print("p99=%r" % (q,))
    print("rate=%.0f/s" % (len(vals) / max(t1 - t0, 1e-9)))
    print("peak_extra=%.1f KiB" % (peak / 1024.0))


if __name__ == "__main__":
    main()

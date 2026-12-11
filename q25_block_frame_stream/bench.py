# -*- coding: utf-8 -*-
"""只打印指标：帧吞吐与峰值额外内存。"""
import time
import tracemalloc

import cases
from core import BlockFrameDecoder


def main():
    data = cases.big_stream(7, 8 << 20)
    blobs = cases.blocks(data, 4096)
    total = sum(len(b) for b in blobs)

    tracemalloc.start()
    dec = BlockFrameDecoder()
    for b in blobs:
        dec.feed(b)
    dec.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    t0 = time.perf_counter()
    dec = BlockFrameDecoder()
    for b in blobs:
        dec.feed(b)
    dec.finish()
    dt = time.perf_counter() - t0

    print("frames=%d rejected=%d" % (dec.accepted, dec.rejected))
    print("throughput=%.2f MB/s" % ((total / 1048576.0) / dt))
    print("peak_extra=%.1f KiB" % (peak / 1024.0))


if __name__ == "__main__":
    main()

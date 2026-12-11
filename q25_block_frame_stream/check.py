# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 任意切分 / 非法输入被拒 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import BlockFrameDecoder
from core.gold import BlockFrameDecoder as GoldDecoder


def run(cls, data, sizes, limit=cases.MAX_PAYLOAD):
    dec = cls(limit)
    frames = []
    pos = 0
    for k in sizes:
        frames.extend(dec.feed(data[pos:pos + k]))
        pos += k
    frames.extend(dec.finish())
    return frames, dec.rejected, dec.accepted


def best(fn, times=3):
    b = None
    for _ in range(times):
        t0 = time.perf_counter()
        fn()
        dt = time.perf_counter() - t0
        if b is None or dt < b:
            b = dt
    return b


def main():
    seen = 0
    for seed in (11, 12, 13):
        for data in (cases.clean_stream(seed, 40), cases.dirty_stream(seed)):
            for limit in (cases.MAX_PAYLOAD, 64, 300):
                want, want_rej, want_acc = run(GoldDecoder, data, [len(data)], limit)
                for step in (1, 7, 97, 4096):
                    got, got_rej, got_acc = run(
                        BlockFrameDecoder, data, cases.sizes_for(len(data), step), limit)
                    assert got == want, "上限 %d、切块 %d：帧序列与参照不一致" % (limit, step)
                    assert got_rej == want_rej, "上限 %d、切块 %d：拒绝计数 %d != 参照 %d" % (
                        limit, step, got_rej, want_rej)
                    assert got_acc == want_acc, "上限 %d、切块 %d：接纳计数与参照不一致" % (limit, step)
                    seen += len(got)

    data = cases.big_stream(21, 8 << 20)
    blobs = cases.blocks(data, 4096)
    total = sum(len(b) for b in blobs)
    del data

    tracemalloc.start()
    dec = BlockFrameDecoder()
    for b in blobs:
        part = dec.feed(b)
        del part
    dec.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 48 * 1024, "峰值额外内存 %d 字节超过 48 KB" % peak

    def sweeps():
        for _ in range(2):
            d = BlockFrameDecoder()
            for b in blobs:
                d.feed(b)
            d.finish()

    dt = best(sweeps, 2) / 2.0
    mbs = (total / 1048576.0) / dt
    assert mbs >= 20.0, "吞吐 %.2f MB/s 低于 20 MB/s" % mbs

    payload = b"\x01\x02\x03" * 40
    good = cases.frame_of(payload, 7, 5)
    bad = cases.break_block(cases.frame_of(b"\xde\xad" * 30, 1, 6), 2)
    dec = BlockFrameDecoder()
    got = dec.feed(b"zz" + bad + good)
    assert [p for _, _, p in got] == [payload], "坏帧之后的好帧未被接纳"
    assert dec.rejected >= 1, "坏帧未被拒绝"
    got = dec.feed(good)
    assert [p for _, _, p in got] == [payload], "拒绝坏帧后入口不可用"

    dec = BlockFrameDecoder()
    assert dec.feed(good[:-1]) == [], "残帧不该被接纳"
    dec.finish()
    assert dec.rejected == 1, "尾部残片未被拒绝（%d）" % dec.rejected

    print("frames=%d peak=%.1f KiB throughput=%.1f MB/s rejected=%d"
          % (seen, peak / 1024.0, mbs, dec.rejected))


if __name__ == "__main__":
    main()

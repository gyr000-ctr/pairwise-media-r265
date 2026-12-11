# -*- coding: utf-8 -*-
"""验收：只断行为（不变量 / 与只读参照一致 / 分批与合并无关 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import OnlineHistogram
from core.gold import OnlineHistogram as GoldHistogram


def feed(cls, edges, values, step):
    h = cls(edges)
    rej = 0
    for i in range(0, len(values), step):
        rej += h.update(values[i:i + step])
    return h, rej


def main():
    for name, values in cases.correctness_cases():
        want, want_rej = feed(GoldHistogram, cases.edges(), values, 1 << 20)
        empty = want.snapshot()[0] == 0
        for step in (1, 13, 4096):
            h, rej = feed(OnlineHistogram, cases.edges(), values, step)
            assert h.snapshot() == want.snapshot(), "%s：切块 %d 快照与参照不一致" % (name, step)
            assert rej == want_rej, "%s：切块 %d 拒绝计数 %d != 参照 %d" % (
                name, step, rej, want_rej)
            for num, den in ((1, 100), (13, 100), (1, 2), (97, 100), (1, 1)):
                if empty:
                    try:
                        h.quantile(num, den)
                        raise AssertionError("%s：空直方图给出了分位点" % name)
                    except ValueError:
                        continue
                got = h.quantile(num, den)
                assert got == want.quantile(num, den), "%s：分位 %d/%d 归属不一致" % (
                    name, num, den)

    values = cases.long_tail(11, 4000)
    parts = [values[i::4] for i in range(4)]
    left = [feed(OnlineHistogram, cases.edges(), parts[0], 7)[0],
            feed(OnlineHistogram, cases.edges(), parts[1], 7)[0]]
    mid = feed(OnlineHistogram, cases.edges(), parts[2], 5)[0]
    right = feed(OnlineHistogram, cases.edges(), parts[3], 3)[0]
    rolled = feed(OnlineHistogram, cases.edges(), values, 4096)[0]
    a = OnlineHistogram(cases.edges())
    a.merge(left[0])
    a.merge(left[1])
    a.merge(mid)
    a.merge(right)
    assert a.snapshot() == rolled.snapshot(), "分四次合并与一次喂入的结果不一致"
    b = OnlineHistogram(cases.edges())
    b.merge(right)
    b.merge(mid)
    b.merge(left[0])
    b.merge(left[1])
    assert b.snapshot() == rolled.snapshot(), "合并顺序改变了结果"

    mine = OnlineHistogram(cases.edges())
    mine.update(values)
    tainted = cases.tainted(13)
    rej = mine.update(tainted)
    keep = [v for v in tainted
            if type(v) is int and cases.EDGES[0] <= v < cases.EDGES[-1]]
    assert rej == len(tainted) - len(keep), "非法样本未按条计入（%d）" % rej
    kept = OnlineHistogram(cases.edges())
    kept.update(values)
    kept.update(keep)
    assert mine.snapshot() == kept.snapshot(), "非法样本影响了合法样本的累计"

    other = OnlineHistogram(cases.shifted_edges())
    try:
        mine.merge(other)
        raise AssertionError("边界不同的实例被静默合并")
    except ValueError:
        pass
    assert mine.snapshot() == kept.snapshot(), "合并失败改动了已累积的计数"

    empty = OnlineHistogram(cases.edges())
    assert empty.snapshot()[0] == 0
    try:
        empty.quantile(1, 2)
        raise AssertionError("空直方图给出了分位点")
    except ValueError:
        pass

    h = OnlineHistogram(cases.edges())
    tracemalloc.start()
    rej = h.update(cases.stream_values(21, 1000000))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 8 * 1024, "峰值额外内存 %d 字节超过 8 KB" % peak
    assert h.snapshot()[0] + rej == 1000000, "接受条数与接受加拒绝之和对不上"
    assert sum(h.snapshot()[4]) == h.snapshot()[0], "桶计数之和与接受条数对不上"

    vals = cases.bench_values()
    box = OnlineHistogram(cases.edges())
    box.update(vals)
    t0 = time.perf_counter()
    for _ in range(2):
        tmp = OnlineHistogram(cases.edges())
        tmp.update(vals)
        tmp.quantile(99, 100)
    dt = (time.perf_counter() - t0) / 2.0
    rate = len(vals) / dt
    assert rate >= 500000.0, "吞吐 %.0f 条/秒 低于 50 万条/秒" % rate

    print("count=%d peak=%.1f KiB rate=%.0f/s total=%d spans=%d"
          % (h.snapshot()[0], peak / 1024.0, rate, h.snapshot()[3],
             len(h.snapshot()[4])))


if __name__ == "__main__":
    main()

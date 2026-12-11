# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 顺序无关 / 非法被拒 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import merge_shards
from core.gold import merge_shards as gold_merge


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
    total_rows = 0
    for name, evs in cases.correctness_cases():
        want, want_rej = gold_merge(evs)
        got, got_rej = merge_shards(evs)
        assert got == want, "%s：归并结果与参照不一致" % name
        assert got_rej == want_rej, "%s：拒绝计数 %d != 参照 %d" % (name, got_rej, want_rej)
        back, back_rej = merge_shards(reversed(evs))
        assert (back, back_rej) == (got, got_rej), "%s：结果与回报顺序有关" % name
        assert merge_shards(iter(evs))[0] == got, "%s：迭代器输入不一致" % name
        total_rows += len(got)

    evs = cases.big_events()
    tracemalloc.start()
    rows, rejected = merge_shards(iter(evs))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert rejected == 0, "大输入出现误拒 %d 条" % rejected
    assert rows == gold_merge(evs)[0], "大输入归并结果与参照不一致"
    assert peak <= 32 * 1024, "峰值额外内存 %d 字节超过 32 KB" % peak

    t_evs = cases.timing_events()
    tb = best(lambda: cases.baseline_pool(t_evs), 2)
    tr = best(lambda: merge_shards(t_evs))
    ratio = tb / max(tr, 1e-9)
    assert ratio >= 3.0, "吞吐仅 %.1f 倍" % ratio

    bad = cases.dirty_events(9)
    good = cases.events(30, 10)
    rows_bad, rej_bad = merge_shards(bad)
    assert rej_bad >= 8, "畸形事件未被拒绝（%d）" % rej_bad
    rows_mix, rej_mix = merge_shards(bad + good)
    want_mix, _ = gold_merge(bad + good)
    assert rows_mix == want_mix, "拒绝畸形事件后结果与参照不一致"
    assert rej_mix == rej_bad, "畸形事件之后的好事件被误拒"

    print("rows=%d peak=%.1f KiB speedup=%.1fx rejected=%d"
          % (total_rows, peak / 1024.0, ratio, rej_bad))


if __name__ == "__main__":
    main()

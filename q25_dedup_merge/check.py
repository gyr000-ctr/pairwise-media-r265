# -*- coding: utf-8 -*-
"""验收：只断行为（与只读参照一致 / 顺序与重放无关 / 非法被拒 / 资源与吞吐）。"""
import time
import tracemalloc

import cases
from core import RecordDedup
from core.gold import RecordDedup as GoldDedup


def run(cls, blob, step):
    box = cls()
    pos = 0
    while pos < len(blob):
        box.push(blob[pos:pos + step])
        pos += step
    return box, box.finish()


def counters(box):
    return (box.accepted, box.replayed, box.conflicts, box.rejected)


def best(fn, times=2):
    b = None
    for _ in range(times):
        t0 = time.perf_counter()
        fn()
        dt = time.perf_counter() - t0
        if b is None or dt < b:
            b = dt
    return b


def main():
    for name, blob, _pool in cases.correctness_cases():
        want, want_rows = run(GoldDedup, blob, len(blob) + 1)
        for step in (1, 7, 24, 4096):
            box, rows = run(RecordDedup, blob, step)
            assert rows == want_rows, "%s：切块 %d 输出与参照不一致" % (name, step)
            assert counters(box) == counters(want), "%s：切块 %d 计数 %r != 参照 %r" % (
                name, step, counters(box), counters(want))

    trips, pool = cases.triples(31, 9, 3, 60)
    blob = cases.blob_of(trips)
    base, base_rows = run(RecordDedup, blob, 5)
    again, again_rows = run(RecordDedup, blob + blob, 5)
    assert again_rows == base_rows, "重复上报改变了输出"
    assert again.accepted == base.accepted, "重复上报改变了互异记录数"
    assert again.replayed == base.replayed + len(trips), "重放计数不符合预期"
    order, order_rows = run(RecordDedup, cases.replay_blob(trips, 32), 11)
    assert order_rows == base_rows, "乱序上报改变了输出"

    victim = pool[0]
    clash = cases.record(victim[0], victim[1], victim[2] ^ 0xAA55AA55)
    mixed, mixed_rows = run(RecordDedup, blob + clash, 7)
    want_mix, want_mix_rows = run(GoldDedup, blob + clash, len(blob) + 1)
    assert mixed_rows == want_mix_rows, "冲突记录号的输出与参照不一致"
    assert counters(mixed) == counters(want_mix), "冲突计数与参照不一致"
    assert mixed.conflicts == 1, "冲突未被计数（%d）" % mixed.conflicts
    assert all(rid != victim[0] for rid, _, _ in mixed_rows), "冲突记录号仍被输出"
    others = tuple((r, v, d) for r, v, d in base_rows if r != victim[0])
    assert mixed_rows == others, "冲突记录号波及其它记录号"
    dirty = b"".join(cases.dirty_bits(34))
    polluted, polluted_rows = run(RecordDedup, blob + dirty, 13)
    assert polluted.rejected >= 6, "畸形记录未被拒绝（%d）" % polluted.rejected
    assert polluted_rows == base_rows, "畸形记录改动了已接纳的结果"
    tail, tail_rows = run(RecordDedup, blob[:-5], 4096)
    want_tail, want_tail_rows = run(GoldDedup, blob[:-5], len(blob))
    assert tail_rows == want_tail_rows, "残尾之后的结果与参照不一致"
    assert counters(tail) == counters(want_tail), "残尾的计数与参照不一致"
    assert tail.rejected == 1, "残尾未被拒绝（%d）" % tail.rejected

    big, _bigpool = cases.big_trips()
    big_blob = cases.blob_of(big)
    tracemalloc.start()
    box = RecordDedup()
    for i in range(0, len(big_blob), 4096):
        box.push(big_blob[i:i + 4096])
    rows = box.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak <= 64 * 1024, "峰值额外内存 %d 字节超过 64 KB" % peak
    assert box.rejected == 0, "大上报流出现误拒"
    want_box = GoldDedup()
    want_box.push(big_blob)
    assert rows == want_box.result(), "大上报流输出与参照不一致"

    small, _spool = cases.timing_trips()
    tb = best(lambda: cases.baseline_merge(small))
    tr = best(lambda: run(RecordDedup, cases.blob_of(small), 4096))
    ratio = tb / max(tr, 1e-9)
    assert ratio >= 4.0, "吞吐仅 %.1f 倍" % ratio

    print("rows=%d peak=%.1f KiB speedup=%.1fx replayed=%d conflicts=%d"
          % (len(rows), peak / 1024.0, ratio, box.replayed, box.conflicts))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""种子语料：定长上报记录（重放 + 冲突 + 畸形）。"""
import random

REC = 24
LEN_MAX = 1 << 20


def record(rid, ver, dig, length=256, reserved=0):
    return (rid.to_bytes(4, "little") + ver.to_bytes(4, "little")
            + dig.to_bytes(8, "little") + length.to_bytes(4, "little")
            + reserved.to_bytes(4, "little"))


def triples(seed, rids, vers, reports):
    rnd = random.Random(seed)
    pool = []
    for rid in range(1, rids + 1):
        for ver in range(1, vers + 1):
            pool.append((rid, ver, rnd.getrandbits(63)))
    out = []
    for _ in range(reports):
        out.append(rnd.choice(pool))
    return out, pool


def blob_of(trips, length=256):
    return b"".join(record(rid, ver, dig, length) for rid, ver, dig in trips)


def replay_blob(trips, seed):
    rnd = random.Random(seed)
    order = list(trips)
    rnd.shuffle(order)
    out = []
    for t in order:
        out.append(t)
        if rnd.random() < 0.35:
            out.append(t)
    return blob_of(out)


def conflict_blob(pool, seed):
    rnd = random.Random(seed)
    rid, ver, dig = pool[0]
    return record(rid, ver, dig ^ 0xAA55AA55)


def dirty_bits(seed):
    rnd = random.Random(seed)
    return [
        record(0, 3, 7, 16),
        record(5, 0, 7, 16),
        record(6, 2, 7, 0),
        record(7, 2, 7, LEN_MAX + 1),
        record(8, 2, 7, 16, reserved=1),
        record(9, 2, 7, 16)[:-3],
        b"\x00\x01",
    ]


def correctness_cases():
    small, spool = triples(1, 6, 3, 30)
    mid, mpool = triples(2, 14, 2, 90)
    return [
        ("small", blob_of(small), spool),
        ("replay", replay_blob(mid, 3), mpool),
        ("conflict", blob_of(mid) + conflict_blob(mpool, 4), mpool),
        ("dirty", blob_of(small) + b"".join(dirty_bits(5)), spool),
        ("empty", b"", spool),
        ("tail", blob_of(small)[:-5], spool),
    ]


def big_trips():
    return triples(77, 120, 3, 120000)


def timing_trips():
    return triples(78, 60, 2, 1200)


def baseline_merge(trips):
    """现网朴素实现：每来一条都整表重扫，查询时再从头挑最大版本。"""
    log = list(trips)
    n = len(log)
    out = []
    for i in range(n):
        rid, ver, dig = log[i]
        keep = True
        for j in range(n):
            r2, v2, d2 = log[j]
            if r2 != rid:
                continue
            if v2 > ver or (v2 == ver and d2 != dig):
                keep = False
                break
        if keep:
            out.append((rid, ver, dig))
    return sorted(out)

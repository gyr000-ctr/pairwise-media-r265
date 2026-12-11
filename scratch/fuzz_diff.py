# -*- coding: utf-8 -*-
"""Differential fuzz: our core.BlockFrameDecoder vs read-only gold.

Covers the five required categories, every malformed class, arbitrary
chunkings / chunk types / limits / truncations, plus 8-thread equivalence.
Run: python3 -I fuzz_diff.py
"""
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

TASK = "/home/gyr/feedback/uid82282/q25_block_frame_stream"
sys.path.insert(0, TASK)

import cases  # noqa: E402
from core import BlockFrameDecoder as Our  # noqa: E402
from core.gold import BlockFrameDecoder as Gold  # noqa: E402

FAILS = []
CHUNK_TYPES = ("bytes", "bytearray", "memoryview")


def as_chunk(b, kind):
    if kind == "bytes":
        return bytes(b)
    if kind == "bytearray":
        return bytearray(b)
    return memoryview(b)


def chunks_for(data, rnd, mode):
    """Return a list of byte chunks (raw bytes) under a cutting strategy."""
    n = len(data)
    if mode == "whole":
        return [data]
    if mode == "one":
        return [bytes((x,)) for x in data]
    if mode == "fixed":
        step = rnd.choice([1, 2, 3, 7, 8, 13, 16, 17, 31, 64, 97, 256, 4096])
        return [data[i:i + step] for i in range(0, n, step)]
    if mode == "random":
        out = []
        pos = 0
        while pos < n:
            k = rnd.randrange(1, 64) if rnd.random() < 0.8 else rnd.randrange(1, 4097)
            k = min(k, n - pos)
            out.append(data[pos:pos + k])
            pos += k
        return out
    if mode == "misalign":
        # cuts deliberately near block/frame boundaries and mid-frame
        out = []
        pos = 0
        landmarks = []
        # every 17-ish / 16-ish offset walk
        for step in (16, 17, 18, 33, 1395):
            p = rnd.randrange(0, min(step, max(1, n)))
            while p < n:
                landmarks.append(p)
                p += step + rnd.randrange(-3, 4)
        landmarks = sorted(set(p for p in landmarks if 0 < p < n))
        prev = 0
        for p in landmarks:
            out.append(data[prev:p])
            prev = p
        out.append(data[prev:])
        return [c for c in out if c]
    raise ValueError(mode)


def drive(cls, data, chunk_raws, limit, ctype):
    dec = cls(limit)
    per_feed = []
    for c in chunk_raws:
        per_feed.append(dec.feed(as_chunk(c, ctype)))
    tail = dec.finish()
    return per_feed, tail, dec.accepted, dec.rejected


def compare_stream(data, modes=("whole", "one", "fixed", "random", "misalign"),
                   limits=(cases.MAX_PAYLOAD, 64, 300, 0, 9, 2048),
                   ctypes=CHUNK_TYPES, label=""):
    rnd = random.Random(hash(label) & 0xFFFF if label else 1234)
    for limit in limits:
        for mode in modes:
            raws = chunks_for(data, rnd, mode)
            for ctype in ctypes:
                try:
                    g_pf, g_tail, g_acc, g_rej = drive(Gold, data, raws, limit, ctype)
                    o_pf, o_tail, o_acc, o_rej = drive(Our, data, raws, limit, ctype)
                except Exception as e:  # noqa
                    FAILS.append((label, limit, mode, ctype, "RAISE", repr(e)))
                    return
                g_frames = [f for lst in g_pf for f in lst]
                o_frames = [f for lst in o_pf for f in lst]
                if g_frames != o_frames or g_tail != o_tail or g_acc != o_acc or g_rej != o_rej:
                    FAILS.append((label, limit, mode, ctype, "MISMATCH",
                                   {"g_frames": g_frames[:5], "o_frames": o_frames[:5],
                                    "gn": len(g_frames), "on": len(o_frames),
                                    "g_acc": g_acc, "o_acc": o_acc,
                                    "g_rej": g_rej, "o_rej": o_rej,
                                    "datalen": len(data), "mode": mode}))
                    return
                # step-by-step feed outputs must align too
                for i, (a, b) in enumerate(zip(g_pf, o_pf)):
                    if a != b:
                        FAILS.append((label, limit, mode, ctype, "FEED%d" % i,
                                      {"g": a, "o": b}))
                        return


def build_category_streams():
    streams = {}
    # 1) single frame: every payload length around boundaries + kinds
    s = b""
    for ln in [0, 1, 7, 8, 9, 15, 16, 17, 24, 25, 120, 2047, 2048]:
        for kind in (1, 7, 15):
            s += cases.frame_of(bytes((ln & 0xFF,)) * ln if ln else b"", kind, ln ^ 0x5A5A)
    streams["cat1_single"] = s

    # 2) consecutive multiple frames, varied sizes
    rnd = random.Random(1)
    s = b"".join(cases.frame_of(rnd.randbytes(rnd.randrange(0, 500)),
                                rnd.choice(cases.KINDS), rnd.randrange(1 << 32))
                 for _ in range(60))
    streams["cat2_consecutive"] = s

    # 3) cross-block frames: long payloads spanning many blocks
    s = b""
    for ln in [16, 17, 32, 33, 100, 127, 128, 129, 500, 1000, 1300, 2000]:
        payload = bytes((i * 7 + 3) & 0xFF for i in range(ln))
        s += cases.frame_of(payload, 5, ln)
    streams["cat3_cross_block"] = s

    # 4) full-block-length payload: 7+L == k*16 exactly  => L = 9 mod 16
    s = b""
    for k in range(1, 130):
        ln = 16 * k - 7
        if ln > cases.MAX_PAYLOAD:
            break
        s += cases.frame_of(bytes((k & 0xFF,)) * ln, 8, k)
    # plus exact max: L=2041 -> body 2048 = 128 blocks no padding
    s += cases.frame_of(b"\xAB" * 2041, 15, 0xFFFFFFFF)
    streams["cat4_full_block"] = s

    # 5) stray bytes interspersed, including sync-like runs and random junk
    rnd = random.Random(99)
    s = b""
    for k in range(40):
        s += bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 12)))
        if k % 3 == 0:
            s += b"\x51" * rnd.randrange(1, 5)   # sync-shaped junk
        s += cases.frame_of(rnd.randbytes(rnd.randrange(0, 200)),
                            rnd.choice(cases.KINDS), rnd.randrange(1 << 32))
    s += b"\x00\x51\x7a\x7a"  # trailing junk incl sync-shaped byte
    streams["cat5_stray"] = s
    return streams


def build_malformed_streams():
    streams = {}
    rnd = random.Random(20261212)

    # A) length field vs block count contradiction, but L within cap
    s = b""
    for i in range(30):
        ln = rnd.randrange(0, 200)
        fr = cases.frame_of(rnd.randbytes(ln), rnd.choice(cases.KINDS), i)
        target = rnd.choice([0, 1, 7, 8, 9, 15, 16, 17, 31, 32, 33,
                             ln + rnd.randrange(1, 40), rnd.randrange(200, 400)])
        s += cases.break_len(fr, target)
        s += cases.frame_of(b"after-len-" + bytes([i]), 2, 1000 + i)  # good neighbour
    streams["mal_len_contradiction"] = s

    # B) declared length over payload cap (various limits exercised by runner)
    s = b""
    for i in range(20):
        fr = cases.frame_of(rnd.randbytes(rnd.randrange(0, 100)), 1, i)
        s += cases.break_len(fr, rnd.choice([2049, 300, 64, 5000, 60000, 65535]))
        s += cases.frame_of(b"after-overlen", 4, 2000 + i)
    streams["mal_len_overcap"] = s

    # C) kind out of range
    s = b""
    for i in range(20):
        fr = cases.frame_of(rnd.randbytes(rnd.randrange(0, 120)), rnd.choice(cases.KINDS), i)
        s += cases.break_kind(fr, rnd.choice([0, 16, 17, 255, 128]))
        s += cases.frame_of(b"after-badkind", 6, 3000 + i)
    streams["mal_kind"] = s

    # D) forged block checksum (corrupt check byte; corrupt payload byte)
    s = b""
    for i in range(40):
        ln = rnd.randrange(0, 260)
        fr = cases.frame_of(rnd.randbytes(ln), rnd.choice(cases.KINDS), i)
        if rnd.random() < 0.5:
            fr = cases.break_block(fr, rnd.randrange(cases.nblocks(ln)))
        else:
            fr = cases.break_payload(fr, ln)
        s += fr
        s += cases.frame_of(b"after-badchk-%d" % i, 9, 4000 + i)
    streams["mal_checksum"] = s

    # E) fully random mutated soup around good frames + truncations handled separately
    s = cases.dirty_stream(777, 60)
    streams["mal_dirty_soup"] = s
    return streams


def explicit_category_assertions():
    """Direct spec-level checks on our decoder (not just oracle equality)."""
    # cat1 single
    p = b"hello-frame"
    d = Our()
    got = d.feed(cases.frame_of(p, 1, 42))
    assert got == [(42, 1, p)], got
    assert d.accepted == 1 and d.rejected == 0
    assert d.finish() == [] and d.rejected == 0

    # cat2 consecutive, one feed
    frames = [(i, (i % 15) + 1, bytes([i & 255]) * (i * 3 % 300)) for i in range(50)]
    blob = b"".join(cases.frame_of(p, k, seq) for seq, k, p in frames)
    d = Our()
    got = d.feed(blob)
    assert got == frames, "consecutive mismatch"
    d.finish()
    assert d.accepted == 50

    # cat3 cross-block with every possible 1-byte cut offset
    p = bytes((i * 13 + 5) & 0xFF for i in range(1300))
    fr = cases.frame_of(p, 3, 7)
    for cut in range(1, len(fr)):
        d = Our()
        g1 = d.feed(fr[:cut])
        assert g1 == [], (cut, g1)
        g2 = d.feed(fr[cut:])
        assert g2 == [(7, 3, p)], ("cut", cut, g2)
        assert d.finish() == []
        assert d.rejected == 0, ("cut tail rej", cut, d.rejected)

    # cat4 exact full-block payload L=2041 (body exactly 128 blocks, zero padding)
    p = b"F" * 2041
    fr = cases.frame_of(p, 15, 0xDEADBEEF)
    assert cases.nblocks(2041) == 128 and len(fr) == 1 + 128 * 17
    d = Our()
    got = d.feed(fr)
    assert got == [(0xDEADBEEF, 15, p)], got
    assert d.finish() == []

    # cat5a) plain stray bytes (no sync value) around a frame -> clean accept
    p = b"stray-ok"
    fr = cases.frame_of(p, 2, 9)
    d = Our()
    got = d.feed(b"\x00\x11\x7a\xaa" + fr + b"\xbb\xcc")
    assert got == [(9, 2, p)], got
    assert d.finish() == [] and d.rejected == 0 and d.accepted == 1

    # cat5b) sync-shaped junk forms invalid candidates (counted), but the
    # real following frame is still found and accepted.
    d = Our()
    got = d.feed(b"\x51\x51\x7a" + fr)
    assert got == [(9, 2, p)], got
    assert d.finish() == []
    assert d.accepted == 1 and d.rejected == 2, d.rejected

    # tail fragment must be rejected exactly once and never emitted
    good = cases.frame_of(b"\x01\x02\x03" * 40, 7, 5)
    d = Our()
    assert d.feed(good[:-1]) == []
    assert d.finish() == []
    assert d.rejected == 1 and d.accepted == 0

    # bad frame does not swallow neighbours; decoder stays usable
    payload = b"\x01\x02\x03" * 40
    goodf = cases.frame_of(payload, 7, 5)
    badf = cases.break_block(cases.frame_of(b"\xde\xad" * 30, 1, 6), 2)
    d = Our()
    got = d.feed(b"zz" + badf + goodf)
    assert [x[2] for x in got] == [payload], got
    assert d.rejected >= 1
    got2 = d.feed(goodf)
    assert [x[2] for x in got2] == [payload]

    # feed after finish raises (mirrors oracle contract)
    d = Our()
    d.finish()
    try:
        d.feed(b"\x51")
    except ValueError:
        pass
    else:
        raise AssertionError("feed after finish did not raise")

    # non-bytes chunk counts one rejection and stream stays alive
    d = Our()
    assert d.feed(12345) == []
    assert d.rejected == 1
    assert d.feed(cases.frame_of(b"ok", 1, 1)) == [(1, 1, b"ok")]


def threading_test():
    rnd = random.Random(31337)
    streams = []
    for t in range(8):
        seed = 1000 + t
        data = cases.clean_stream(seed, 30) + cases.dirty_stream(seed + 1, 20)
        # add a long cross-block frame
        data += cases.frame_of(rnd.randbytes(1500), rnd.choice(cases.KINDS), seed)
        cut_mode = rnd.choice(["fixed", "random"])
        raws = chunks_for(data, random.Random(seed), cut_mode)
        ctype = CHUNK_TYPES[t % 3]
        streams.append((data, raws, ctype))

    def run_one(idx):
        data, raws, ctype = streams[idx]
        dec = Our()
        out = []
        for c in raws:
            out.extend(dec.feed(as_chunk(c, ctype)))
        out.extend(dec.finish())
        return out, dec.accepted, dec.rejected

    # sequential reference with our decoder
    seq = [run_one(i) for i in range(8)]
    # gold reference per stream (whole feed)
    gold_ref = []
    for data, _, _ in streams:
        g = Gold(2048)
        gf = g.feed(data)
        gf.extend(g.finish())
        gold_ref.append((gf, g.accepted, g.rejected))

    with ThreadPoolExecutor(max_workers=8) as ex:
        par = list(ex.map(run_one, range(8)))

    for i in range(8):
        assert par[i] == seq[i], ("thread vs seq ours", i)
        assert par[i][0] == gold_ref[i][0], ("thread vs gold frames", i)
        assert par[i][1] == gold_ref[i][1], ("thread vs gold accepted", i)
        assert par[i][2] == gold_ref[i][2], ("thread vs gold rejected", i)

    # heavier shared-process stress: 32 tasks across 8 workers, repeated
    def worker(j):
        data = cases.dirty_stream(500 + j, 12)
        raws = chunks_for(data, random.Random(j), "random")
        dec = Our()
        out = []
        for c in raws:
            out.extend(dec.feed(c))
        out.extend(dec.finish())
        g = Gold(2048)
        gf = g.feed(data)
        gf.extend(g.finish())
        assert out == gf and dec.accepted == g.accepted and dec.rejected == g.rejected
        return len(out)
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(worker, range(32)))
    return sum(res)


def main():
    explicit_category_assertions()
    print("[ok] explicit five-category + robustness assertions")

    all_streams = build_category_streams()
    all_streams.update(build_malformed_streams())
    # plus seeded clean/dirty corpora from cases
    for seed in (11, 12, 13, 42, 2026):
        all_streams["clean_%d" % seed] = cases.clean_stream(seed, 40)
        all_streams["dirty_%d" % seed] = cases.dirty_stream(seed)

    count = 0
    for label, data in all_streams.items():
        compare_stream(data, label=label)
        count += 1
        if FAILS:
            break
    print("[ok] differential streams compared:", count, "total bytes ~",
          sum(len(d) for d in all_streams.values()))

    # truncation fuzz: every stream cut at random prefixes, compare whole-prefix drive
    rnd = random.Random(555)
    for label, data in list(all_streams.items())[:12]:
        for _ in range(25):
            k = rnd.randrange(0, len(data) + 1)
            prefix = data[:k]
            compare_stream(prefix, modes=("whole", "random"),
                           limits=(2048, 64, 300), ctypes=("bytes",),
                           label="trunc:%s:%d" % (label, k))
            if FAILS:
                break
        if FAILS:
            break
    print("[ok] truncation fuzz done")

    nframes = threading_test()
    print("[ok] 8-thread equivalence + 32-task stress, threaded frames=", nframes)

    if FAILS:
        print("\n!!! %d FAILURES" % len(FAILS))
        for f in FAILS[:10]:
            print(f)
        sys.exit(1)
    print("\nALL DIFFERENTIAL/CONCURRENCY TESTS PASSED")


if __name__ == "__main__":
    main()

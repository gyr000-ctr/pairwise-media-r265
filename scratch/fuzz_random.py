# -*- coding: utf-8 -*-
"""Randomized differential fuzz vs gold + exhaustive every-cut checks."""
import random
import sys

sys.path.insert(0, "/home/gyr/feedback/uid82282/q25_block_frame_stream")
import cases  # noqa: E402
from core import BlockFrameDecoder as Our  # noqa: E402
from core.gold import BlockFrameDecoder as Gold  # noqa: E402


def chunkify(data, rnd):
    n = len(data)
    strat = rnd.choice(["whole", "fixed", "random", "tiny", "boundary"])
    if strat == "whole":
        return [data]
    if strat == "fixed":
        step = rnd.choice([1, 2, 3, 7, 15, 16, 17, 18, 33, 64, 97, 128, 257, 1024, 4096])
        return [data[i:i + step] for i in range(0, n, step)]
    if strat == "tiny":
        step = rnd.randrange(1, 5)
        return [data[i:i + step] for i in range(0, n, step)]
    if strat == "boundary":
        pts = {0, n}
        p = rnd.randrange(0, 17)
        while p < n:
            pts.add(p)
            p += rnd.choice([16, 17, 34, 1395, rnd.randrange(1, 40)])
        pts = sorted(pts)
        return [data[a:b] for a, b in zip(pts, pts[1:])]
    out, pos = [], 0
    while pos < n:
        k = rnd.choice([1, 1, 2, 8, 16, 17, rnd.randrange(1, 200), rnd.randrange(1, 5000)])
        k = min(k, n - pos)
        out.append(data[pos:pos + k])
        pos += k
    return out


def as_ct(b, ct):
    if ct == 0:
        return bytes(b)
    if ct == 1:
        return bytearray(b)
    return memoryview(b)


def drive(cls, raws, limit, ct):
    d = cls(limit)
    feeds = []
    for c in raws:
        feeds.append(d.feed(as_ct(c, ct)))
    tail = d.finish()
    flat = [f for lst in feeds for f in lst]
    return flat, tail, d.accepted, d.rejected, feeds


def gen_stream(rnd):
    out = bytearray()
    recipe = []
    for _ in range(rnd.randrange(1, 22)):
        choice = rnd.random()
        if choice < 0.18:
            # junk run
            jl = rnd.randrange(0, 14)
            junk = bytes(rnd.randrange(0, 256) for _ in range(jl))
            if rnd.random() < 0.5:
                junk += b"\x51" * rnd.randrange(1, 4)
            out += junk
            recipe.append(("junk", junk))
            continue
        ln = rnd.choice([0, 1, 8, 9, 15, 16, 17, 24, 25, 32, 100, 127, 128, 129,
                         255, 256, 257, 500, 1000, 1300, 2041, 2048,
                         rnd.randrange(0, 2400)])
        kind = rnd.choice(cases.KINDS) if rnd.random() < 0.8 else rnd.choice([0, 16, 128, 255])
        seq = rnd.randrange(1 << 32)
        fr = bytearray(cases.frame_of(rnd.randbytes(ln), kind, seq))
        mut = rnd.random()
        if mut < 0.18:
            # corrupt one checksum byte
            nb = cases.nblocks(ln)
            if nb:
                idx = rnd.randrange(nb)
                fr[1 + idx * 17 + 16] ^= rnd.choice([0x01, 0x7D, 0xFF, 0x80])
        elif mut < 0.32:
            # flip a payload/body byte (checksum now stale)
            if len(fr) > 8:
                fr[rnd.randrange(1, min(len(fr), 8 + ln + 1))] ^= rnd.randrange(1, 256)
        elif mut < 0.42:
            # length field rewritten, sometimes within cap, sometimes huge
            tgt = rnd.choice([0, 1, 8, 9, 16, 17, 64, 300, 2048, 2049, 5000, 60000])
            fr[2] = tgt & 0xFF
            fr[3] = (tgt >> 8) & 0xFF
        elif mut < 0.50:
            fr[1] = rnd.choice([0, 16, 255])
        elif mut < 0.56:
            # random single byte corruption anywhere
            fr[rnd.randrange(len(fr))] ^= rnd.randrange(1, 256)
        out += bytes(fr)
        recipe.append(("frame", ln, kind, mut))
    if rnd.random() < 0.3:
        out += bytes(rnd.randrange(0, 256) for _ in range(rnd.randrange(0, 20)))
    return bytes(out), recipe


def main():
    rnd = random.Random(20261212)
    N = 500
    for it in range(N):
        data, recipe = gen_stream(rnd)
        limit = rnd.choice([2048, 2048, 64, 300, 0, 9, rnd.randrange(0, 2300)])
        raws = chunkify(data, rnd)
        ct = rnd.randrange(3)
        g = drive(Gold, raws, limit, ct)
        o = drive(Our, raws, limit, ct)
        if g[:4] != o[:4] or g[4] != o[4]:
            print("MISMATCH iter", it, "len", len(data), "limit", limit, "ct", ct)
            print("recipe", recipe)
            print("gold:", g[:4])
            print("ours:", o[:4])
            seed = 900000 + it
            with open("/home/gyr/feedback/uid82282/scratch/crash_%d.hex" % it, "w") as f:
                f.write("seed=%d limit=%d ct=%d\n" % (seed, limit, ct))
                f.write(data.hex())
            sys.exit(1)
        if it % 50 == 0:
            print("iter", it, "ok, bytes", len(data), "chunks", len(raws))
    print("random differential: %d streams PASSED" % N)

    # Exhaustive every-cut differential for a battery of frame templates.
    templates = []
    for ln in [0, 1, 7, 8, 9, 15, 16, 17, 23, 24, 25, 31, 32, 33, 100, 127, 128, 129, 255, 256, 257, 500]:
        for kind in (1, 7, 15):
            templates.append(cases.frame_of(bytes((ln * i + 1) & 0xFF for i in range(ln)), kind, ln ^ 0x1234))
    # mutated templates too
    templates.append(cases.break_block(cases.frame_of(b"\xde\xad" * 30, 1, 6), 2))
    templates.append(cases.break_payload(cases.frame_of(b"x" * 100, 3, 1), 100))
    cuts_checked = 0
    for fr in templates:
        for cut in range(0, len(fr) + 1):
            raws = [fr[:cut], fr[cut:]] if cut not in (0, len(fr)) else [fr]
            g = drive(Gold, raws, 2048, 0)
            o = drive(Our, raws, 2048, 0)
            if g[:4] != o[:4]:
                print("CUT MISMATCH len(fr)=", len(fr), "cut=", cut)
                print("gold", g[:4])
                print("ours", o[:4])
                sys.exit(1)
            cuts_checked += 1
    print("exhaustive cuts:", cuts_checked, "feed splits PASSED")
    print("RANDOM FUZZ ALL PASSED")


if __name__ == "__main__":
    main()

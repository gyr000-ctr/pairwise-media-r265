# -*- coding: utf-8 -*-
"""种子语料：分片统计量事件（大偏移小起伏 + 畸形事件）。"""
import random

KEY_MAX = (1 << 31) - 1
N_MAX = 1 << 20


def shard(key, n, mx, my, vx, vy, cxy):
    return (key, n, n * mx, n * my, n * (mx * mx + vx), n * (my * my + vy),
            n * (mx * my + cxy))


def events(count, seed, keys=6, base=1 << 40, spread=1 << 18):
    rnd = random.Random(seed)
    out = []
    for _ in range(count):
        out.append(shard(rnd.randrange(keys), rnd.randrange(2, 4000),
                         base + rnd.randrange(-spread, spread + 1),
                         base + rnd.randrange(-spread, spread + 1),
                         rnd.randrange(1, 5000), rnd.randrange(1, 5000),
                         rnd.randrange(-1200, 1201)))
    return out


def degenerate_events(seed):
    rnd = random.Random(seed)
    out = events(30, seed, keys=3)
    out.insert(4, shard(0, 2, 1 << 20, 1 << 20, 0, 0, 0))
    out.insert(11, shard(0, 3, -(1 << 20), 1 << 20, 1, 1, -(1 << 19)))
    out.insert(17, shard(1, 5, 0, 0, 0, 0, 0))
    return out


def dirty_events(seed):
    out = events(40, seed, keys=4)
    out.append((0, 1, 10, 10, 200, 200, 100))
    out.append((0, 2, 10, 10, 49, 200, 100))
    out.append((-1, 4, 10, 10, 200, 200, 100))
    out.append((1 << 40, 4, 10, 10, 200, 200, 100))
    out.append((2, 1 << 25, 10, 10, 200, 200, 100))
    out.append((2, 4, 10, 10, 200, 200, -((1 << 101))))
    out.append((2, 4, (1 << 71), 10, 200, 200, 100))
    out.append((2, 4, 10, 10, -5, 200, 100))
    out.append((2, 4, 10.0, 10, 200, 200, 100))
    out.append((2, 4, 10, 10, 200, 200))
    out.append([2, 4, 10, 10, 200, 200, 100])
    out.append((2, True, 10, 10, 200, 200, 100))
    return out


def correctness_cases():
    small = events(40, 3)
    mid = events(120, 4, keys=9)
    return [
        ("small", small),
        ("mid", mid),
        ("single_key", events(80, 5, keys=1)),
        ("empty", []),
        ("degenerate", degenerate_events(6)),
        ("dirty", dirty_events(7)),
        ("double", events(60, 8, keys=4, spread=1 << 30)),
    ]


def big_events():
    return events(200000, 77, keys=8)


def timing_events():
    return events(20000, 78, keys=6)


def baseline_pool(events):
    """现网朴素实现：逐条把分片的统计量转成有理数累加，最后再换算。"""
    from fractions import Fraction
    acc = {}
    for ev in events:
        key, n, sx, sy, sxx, syy, sxy = ev
        slot = acc.get(key)
        if slot is None:
            acc[key] = [Fraction(n), Fraction(sx), Fraction(sy),
                        Fraction(sxx), Fraction(syy), Fraction(sxy)]
        else:
            slot[0] += n
            slot[1] += sx
            slot[2] += sy
            slot[3] += sxx
            slot[4] += syy
            slot[5] += sxy
    rows = []
    for key in sorted(acc):
        tot, ax0, ay0, sxx, syy, sxy = acc[key]
        cov = (tot * sxy - ax0 * ay0) / (tot * (tot - 1))
        var_x = tot * sxx - ax0 * ax0
        var_y = tot * syy - ay0 * ay0
        if cov == 0 or var_x <= 0 or var_y <= 0:
            r2 = Fraction(0)
        else:
            scale = tot * (tot - 1)
            r2 = (cov * cov) / ((var_x / scale) * (var_y / scale))
        rows.append((key, int(tot), cov.numerator, cov.denominator,
                     r2.numerator, r2.denominator))
    return rows

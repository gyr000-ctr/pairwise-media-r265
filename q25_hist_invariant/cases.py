# -*- coding: utf-8 -*-
"""种子语料：延迟样本流（对数边界 + 越界与畸形样本）。"""
import random

EDGES = (0, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192,
         12288, 16384, 20000)


def edges():
    return EDGES


def shifted_edges():
    return EDGES[:-1] + (24000,)


def corpus(seed, n, span=20000, base=0):
    rnd = random.Random(seed)
    return [base + rnd.randrange(span) for _ in range(n)]


def long_tail(seed, n):
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        if rnd.random() < 0.03:
            out.append(rnd.randrange(12000, 20000))
        else:
            out.append(rnd.randrange(0, 600))
    return out


def tainted(seed):
    rnd = random.Random(seed)
    base = corpus(seed, 240, span=12000)
    out = []
    for k, v in enumerate(base):
        out.append(v)
        if k % 37 == 5:
            out.append(-1 - rnd.randrange(50))
        elif k % 37 == 11:
            out.append(20000 + rnd.randrange(500))
        elif k % 37 == 17:
            out.append(3.5)
        elif k % 37 == 23:
            out.append(None)
        elif k % 37 == 29:
            out.append(True)
        elif k % 37 == 31:
            out.append("7")
        elif k % 37 == 33:
            out.append(1 << 40)
    return out


def correctness_cases():
    return [
        ("uniform", corpus(1, 900)),
        ("tail", long_tail(2, 1500)),
        ("single", [1234]),
        ("empty", []),
        ("all_below", [-5, -1, -100]),
        ("tainted", tainted(3)),
        ("offset", corpus(4, 400, span=4000, base=1024)),
    ]


def stream_values(seed, n):
    rnd = random.Random(seed)
    for _ in range(n):
        yield rnd.randrange(20000)


def bench_values():
    return corpus(9, 400000, span=20000)


def baseline_quantile(values, edges, num, den):
    """现网朴素实现：每次都把全量样本排序再重算。"""
    from bisect import bisect_right
    vals = sorted(values)
    bins = [0] * (len(edges) - 1)
    for v in vals:
        bins[bisect_right(edges, v) - 1] += 1
    rank = (num * len(vals) + den - 1) // den
    before = 0
    for i in range(len(bins)):
        if rank <= before + bins[i]:
            return (i, before, bins[i])
        before += bins[i]
    return (0, 0, 0)

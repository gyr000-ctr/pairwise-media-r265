# -*- coding: utf-8 -*-
"""在线直方图：流式、精确整数、有界常驻内存、线程安全。

构造时给定一组严格递增的整数边界 edges（长度 3..256）。样本 v 只有在
edges[0] <= v < edges[-1] 时才计入直方图，落在第 i 个桶的条件是
edges[i] <= v < edges[i+1]；越界样本与不是 int 的样本都算非法，计入拒绝条数，
且不得改动任何已累积的计数。

snapshot() 返回 (count, min, max, total, bins)：
    count  已计入的样本条数
    min    已计入样本的最小值（count 为 0 时取 0）
    max    已计入样本的最大值（count 为 0 时取 0）
    total  已计入样本的总和，精确整数（绝不走浮点）
    bins   各桶计数组成的元组，长度为 len(edges)-1

quantile(num, den) 回答第 num/den 分位落在哪个桶：num、den 必须为正整数且
num <= den，count 为 0 时抛 ValueError。秩次取 ceil(num*count/den)，返回
(桶下标, 该桶之前的累计条数, 该桶条数)。

update(values) 吃掉一批样本，返回本批被拒绝的条数；整批在一把实例锁内处理，
与分批方式无关，并发调用等价于按调用顺序逐条串行处理。

merge(other) 把另一个同边界实例并入本实例，边界不同时抛 ValueError，
且不得改动本实例已累积的计数；合并按整数计数逐桶相加，不丢任何一条。

状态规模只取决于边界数（<=255 个桶），与样本量无关；不保存任何样本。
只使用 Python 标准库。
"""

import threading
from bisect import bisect_right

__all__ = ("HistError", "OnlineHistogram")


class HistError(ValueError):
    """样本非法、边界非法或状态不满足查询条件。"""


class OnlineHistogram:
    __slots__ = ("edges", "_bins", "_count", "_min", "_max", "_total", "_lock")

    def __init__(self, edges):
        # 与只读参照一致：先物化边界元组，再做严格校验。
        e = tuple(edges)
        n = len(e)
        if n < 3 or n > 256:
            raise HistError("边界个数不合法")
        for k in range(n):
            if type(e[k]) is not int:
                raise HistError("边界必须是 int")
            if k and e[k] <= e[k - 1]:
                raise HistError("边界必须严格递增")

        self.edges = e
        # 桶计数用精确 Python 整数列表：桶数有上界（255），列表长度固定，
        # 常驻状态 O(桶数) 而与样本量无关；计数不设宽度上限，杜绝大值溢出丢数。
        self._bins = [0] * (n - 1)
        self._count = 0
        self._min = 0
        self._max = 0
        self._total = 0
        # 整批更新/合并/查询都在该锁下完成，保证八线程并发与单线程逐条一致。
        self._lock = threading.Lock()

    def update(self, values):
        """吃进一批样本，返回本批被拒绝的条数。"""
        with self._lock:
            e = self.edges
            bins = self._bins
            lo = e[0]
            hi = e[-1]
            count = self._count
            total = self._total
            mn = self._min
            mx = self._max
            # 空实例时 min/max 尚无定义，用 None 作为“首条已接受样本”哨兵。
            if count == 0:
                mn = None
                mx = None
            rejected = 0
            br = bisect_right

            for v in values:
                # 必须是精确 int：bool、float（哪怕整数值）、str、None 等一律非法。
                if type(v) is not int:
                    rejected += 1
                    continue
                # 左闭右开：edges[0] <= v < edges[-1]。
                if v < lo or v >= hi:
                    rejected += 1
                    continue

                # 与参照相同的归桶下标：bisect_right(edges, v) - 1，
                # 边界点 v == e[i] 归入第 i 桶。
                i = br(e, v) - 1
                bins[i] += 1
                count += 1
                total += v
                if mn is None:
                    mn = v
                    mx = v
                else:
                    if v < mn:
                        mn = v
                    if v > mx:
                        mx = v

            # 整批处理完才回写：循环中若出现意外异常，已累积状态保持不变。
            self._count = count
            self._total = total
            self._min = 0 if mn is None else mn
            self._max = 0 if mx is None else mx
            return rejected

    def merge(self, other):
        """并入另一个同边界实例。"""
        if not isinstance(other, OnlineHistogram):
            raise HistError("只能合并同类实例")
        if self.edges != other.edges:
            raise HistError("边界不一致")

        # 先在对方锁内取一份一致快照（不可变元组 + 精确整数），
        # 再只在自己的锁内做加法；锁顺序固定为“先对方快照、后自己写”，不会死锁。
        oc, omin, omax, ototal, obins = other.snapshot()
        if oc == 0:
            return None

        with self._lock:
            old_count = self._count
            self._count += oc
            self._total += ototal
            bins = self._bins
            for i in range(len(bins)):
                bins[i] += obins[i]
            if old_count == 0:
                self._min = omin
                self._max = omax
            else:
                if omin < self._min:
                    self._min = omin
                if omax > self._max:
                    self._max = omax
        return None

    def quantile(self, num, den):
        """返回 (桶下标, 该桶之前的累计条数, 该桶条数)。"""
        if type(num) is not int or type(den) is not int:
            raise HistError("分位数不合法")
        if num <= 0 or den <= 0 or num > den:
            raise HistError("分位数不合法")

        with self._lock:
            count = self._count
            if count == 0:
                raise HistError("没有样本")
            bins = tuple(self._bins)

            # 秩次取 ceil(num * count / den)，全部为精确整数运算。
            rank = (num * count + den - 1) // den
            before = 0
            for i, n in enumerate(bins):
                if rank <= before + n:
                    return (i, before, n)
                before += n
        raise HistError("状态不自洽")

    def snapshot(self):
        """返回 (count, min, max, total, bins)。"""
        with self._lock:
            return (
                self._count,
                self._min,
                self._max,
                self._total,
                tuple(self._bins),
            )

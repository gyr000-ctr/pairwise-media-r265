# -*- coding: utf-8 -*-
"""在线直方图组件（桩）。

构造时给定一组严格递增的整数边界 edges（长度 3..256）。样本 v 只有在
edges[0] <= v < edges[-1] 时才计入直方图，落在第 i 个桶的条件是
edges[i] <= v < edges[i+1]；越界样本与不是 int 的样本都算非法，计入拒绝条数，
且不得改动任何已累积的计数。

snapshot() 返回 (count, min, max, total, bins)：
    count  已计入的样本条数
    min    已计入样本的最小值（count 为 0 时取 0）
    max    已计入样本的最大值（count 为 0 时取 0）
    total  已计入样本的总和，精确整数
    bins   各桶计数组成的元组，长度为 len(edges)-1

quantile(num, den) 回答第 num/den 分位落在哪个桶：num、den 必须为正整数且
num <= den，count 为 0 时抛 ValueError。秩次取 ceil(num*count/den)，返回
(桶下标, 该桶之前的累计条数, 该桶条数)。

update(values) 吃掉一批样本，返回本批被拒绝的条数。
merge(other) 把另一个同边界实例并入本实例，边界不同时抛 ValueError，
且不得改动本实例已累积的计数。
所有结果都与分批方式、合并顺序无关。
"""


class HistError(ValueError):
    """样本非法、边界非法或状态不满足查询条件。"""


class OnlineHistogram:
    def __init__(self, edges):
        raise NotImplementedError

    def update(self, values):
        """吃进一批样本，返回本批被拒绝的条数。"""
        raise NotImplementedError

    def merge(self, other):
        """并入另一个同边界实例。"""
        raise NotImplementedError

    def quantile(self, num, den):
        """返回 (桶下标, 该桶之前的累计条数, 该桶条数)。"""
        raise NotImplementedError

    def snapshot(self):
        """返回 (count, min, max, total, bins)。"""
        raise NotImplementedError

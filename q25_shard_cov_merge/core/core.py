# -*- coding: utf-8 -*-
"""分片协方差归并组件（桩）。

每个分片事件是七元组 (key, n, sx, sy, sxx, syy, sxy)，含义为该分片在某个键上
的样本条数、各样本取值的和、以及各样本取值两两乘积的和：

    key   0 .. 2**31-1
    n     2 .. 2**20
    sx, sy      |值| <= 2**70
    sxx, syy    0 .. 2**100
    sxy         |值| <= 2**100

分片必须自洽，也就是 n*sxx - sx*sx 与 n*syy - sy*sy 都不得为负；不自洽的分片、
类型不对的字段、越界的字段都算非法事件。

同一个键上的所有分片合并成池化统计量：N 为条数之和，Sx、Sy、Sxy、Sxx、Syy 为各
一阶量与二阶量之和。池化样本协方差取 (N*Sxy - Sx*Sy) / (N*(N-1))，以约分后的
整数比给出，分母为正；相关系数的平方取 (N*Sxy - Sx*Sy)**2 /
((N*Sxx - Sx*Sx)*(N*Syy - Sy*Sy))，同样以约分整数比给出，符号单独给 -1、0、1；
任一侧方差为零或协方差为零时平方为 0/1、符号为 0。

merge_shards(events) 接受任意可迭代对象，返回 (rows, rejected)：rows 按键升序，
每行为 (key, N, 协方差分子, 协方差分母, 符号, 相关系数平方分子, 相关系数平方分母)。
结果与分片的回报顺序、分批方式无关。
"""


class CovError(ValueError):
    """分片事件非法。"""


def merge_shards(events):
    """返回 (rows, rejected)。"""
    raise NotImplementedError

# -*- coding: utf-8 -*-
"""分片协方差归并组件。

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

实现要点：所有被累加的量在合法事件里都是整数（分片只报整数统计量），因此逐片用
纯 int 精确累加即可，分母恒为 1，不需要有理数；只有每键收尾时才做两次约分。这样
既保持了与逐条有理数累加逐位一致的精确结果，又把热路径压到整数加法，吞吐显著
高于 Fraction 版本，且每键仅常驻 6 个整数槽位，额外内存是 O(键数) 而非 O(事件数)。
"""

from math import gcd

KEY_MAX = (1 << 31) - 1
N_MAX = 1 << 20
S_LIM = 1 << 70
Q_LIM = 1 << 100


class CovError(ValueError):
    """分片事件非法。"""


def merge_shards(events):
    """合并分片事件，返回 ``(rows, rejected)``。

    无模块级可变状态，累加只用局部字典，可在任意多个线程中并发调用；
    结果不依赖回报顺序或分批方式。

    校验规则（与合法事件定义逐条对应，非法事件计入 rejected、绝不抛出）：
      * 必须恰好是 ``tuple``（不做鸭子类型；子类、list 等一律拒绝）；
      * 七个字段都必须恰好是 ``int``（``bool`` 是 ``int`` 子类，须排除）；
      * key∈[0, 2**31-1]、n∈[2, 2**20]、|sx|,|sy|<=2**70、
        sxx,syy∈[0,2**100]、|sxy|<=2**100；
      * 分片自洽：n*sxx - sx*sx >= 0 且 n*syy - sy*sy >= 0。
    """
    acc = {}
    rejected = 0

    for ev in events:
        # 校验与累加融合，避免热路径上的函数调用；规则见上，逐条短路。
        if type(ev) is not tuple or len(ev) != 7:
            rejected += 1
            continue
        key, n, sx, sy, sxx, syy, sxy = ev
        if (type(key) is not int or type(n) is not int or type(sx) is not int
                or type(sy) is not int or type(sxx) is not int
                or type(syy) is not int or type(sxy) is not int
                or not (0 <= key <= KEY_MAX and 2 <= n <= N_MAX
                        and -S_LIM <= sx <= S_LIM and -S_LIM <= sy <= S_LIM
                        and 0 <= sxx <= Q_LIM and 0 <= syy <= Q_LIM
                        and -Q_LIM <= sxy <= Q_LIM
                        and n * sxx >= sx * sx and n * syy >= sy * sy)):
            rejected += 1
            continue
        cur = acc.get(key)
        if cur is None:
            acc[key] = [n, sx, sy, sxx, syy, sxy]
        else:
            cur[0] += n
            cur[1] += sx
            cur[2] += sy
            cur[3] += sxx
            cur[4] += syy
            cur[5] += sxy

    out = []
    for key in sorted(acc):
        tot, sx, sy, sxx, syy, sxy = acc[key]

        # C = N*Sxy - Sx*Sy，D = N*(N-1) > 0（每个合法分片 n>=2，故 N>=2）。
        c = tot * sxy - sx * sy
        d = tot * (tot - 1)

        if c == 0:
            # 协方差为零：协方差 0/1，r2 = 0/1，符号 0。
            cov_num, cov_den = 0, 1
            sign, r2_num, r2_den = 0, 0, 1
        else:
            g = gcd(c if c > 0 else -c, d)
            cov_num = c // g
            cov_den = d // g

            ax = tot * sxx - sx * sx
            ay = tot * syy - sy * sy
            if ax <= 0 or ay <= 0:
                sign, r2_num, r2_den = 0, 0, 1
            else:
                # r2 = (C/D)**2 / ((ax/D)*(ay/D)) = C**2 / (ax*ay)，精确。
                num = c * c
                den = ax * ay
                g2 = gcd(num, den)
                sign = 1 if c > 0 else -1
                r2_num = num // g2
                r2_den = den // g2

        out.append((key, tot, cov_num, cov_den, sign, r2_num, r2_den))

    return out, rejected

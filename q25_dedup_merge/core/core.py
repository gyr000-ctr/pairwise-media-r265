# -*- coding: utf-8 -*-
"""记录去重合并组件（桩）。

上报流是一串定长 24 字节的记录，字段间无空隙，整数均为小端：

    偏移 0..3    rid，32 位，1 .. 2**32-1
    偏移 4..7    version，32 位，1 .. 2**32-1
    偏移 8..15   digest，64 位
    偏移 16..19  length，32 位，1 .. 2**20
    偏移 20..23  reserved，必须全零

rid 或 version 为 0、length 为 0 或超过上限、reserved 非零的记录都算非法。
调用方把上报流按任意字节数切块交给 push()，结束后调用 finish()；
不足一条记录而遗留的尾巴在 finish() 时算一条非法。

去重与合并的约定：
  * 同一个 (rid, version) 上出现两个不同的 digest 即视为该记录号冲突，
    冲突的记录号整条不输出，且不得影响其它记录号；
  * 完全相同的记录重复上报只增加重放计数，不改变输出；
  * 每个不冲突的记录号只输出 version 最大的那一条。

result() 返回按 rid 升序排列的 ((rid, version, digest), ...)。
accepted 为累计接纳的互异记录数，replayed 为重复上报条数，
conflicts 为冲突上报条数，rejected 为非法条数。
"""


class DedupError(ValueError):
    """上报流非法或状态不满足查询条件。"""


class RecordDedup:
    def __init__(self):
        raise NotImplementedError

    def push(self, blob):
        """接纳一段字节，返回本次新接纳的互异记录数。"""
        raise NotImplementedError

    def finish(self):
        """结束上报，返回按 rid 升序的 ((rid, version, digest), ...)。"""
        raise NotImplementedError

    def result(self):
        """返回按 rid 升序的 ((rid, version, digest), ...)。"""
        raise NotImplementedError

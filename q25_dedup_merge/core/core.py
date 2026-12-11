# -*- coding: utf-8 -*-
"""记录去重合并组件（标准库实现）。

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
accepted 为累计接纳的互异 (rid, version) 键数，replayed 为重复上报条数，
conflicts 为与该键首见 digest 不同的上报条数，rejected 为非法条数。

资源与并发：
  * 状态只按“互异 (rid, version) 数”增长，与上报总条数无关；
  * 把 (rid, version) 压成一个 64 位整数键、把首见 digest 与冲突标记
    压进同一个整数值，避免元组/列表对象的常驻开销，峰值额外内存远小于
    朴素整表重扫；
  * 所有公开方法都在同一把锁内完成，八线程并发 push 与单线程逐条结果一致。
"""

import struct
import threading

__all__ = ("RecordDedup", "DedupError")

REC = 24
LEN_MAX = 1 << 20

# 预编译解包器：<IIQII 无填充，恰好 24 字节。
_UNPACK = struct.Struct("<IIQII").unpack_from

_MASK32 = (1 << 32) - 1
_MASK64 = (1 << 64) - 1
# _stat 的值里，第 64 位用作“该 (rid, version) 已出现过不同 digest”标记；
# 低 64 位始终保存该键首见的 digest（计数口径与只读参照一致）。
_TAG_KEY_BAD = 1 << 64


class DedupError(ValueError):
    """上报流非法或状态不满足查询条件。"""


class RecordDedup:
    __slots__ = (
        "_lock",
        "_stat",   # packed (rid<<32|ver) -> first_digest [| _TAG_KEY_BAD]
        "_tail",   # 跨 push 遗留的不足 24 字节尾巴
        "_done",
        "accepted",
        "replayed",
        "conflicts",
        "rejected",
    )

    def __init__(self):
        self._lock = threading.Lock()
        self._stat = {}
        self._tail = b""
        self._done = False
        self.accepted = 0
        self.replayed = 0
        self.conflicts = 0
        self.rejected = 0

    def push(self, blob):
        """接纳一段字节，返回本次新接纳的互异记录数。"""
        with self._lock:
            if self._done:
                raise DedupError("finish() 之后不能再接纳数据")
            # 与参照一致：只接受字节类输入；其它类型按一条非法上报计。
            if not isinstance(blob, (bytes, bytearray, memoryview)):
                self.rejected += 1
                return 0

            # 任意切块边界都在这里重新拼成连续字节流；_tail 永远 < REC。
            data = self._tail + bytes(blob)
            n = len(data)
            pos = 0
            fresh = 0
            stat = self._stat
            unpack = _UNPACK

            while pos + REC <= n:
                rid, ver, dig, ln, rsv = unpack(data, pos)
                pos += REC

                if rid == 0 or ver == 0 or ln == 0 or ln > LEN_MAX or rsv != 0:
                    self.rejected += 1
                    continue

                key = (rid << 32) | ver
                cur = stat.get(key)
                if cur is None:
                    # 该 (rid, version) 首见：登记首见 digest。
                    stat[key] = dig
                    self.accepted += 1
                    fresh += 1
                    continue

                if (cur & _MASK64) == dig:
                    # 与首见记录完全相同：重放。
                    self.replayed += 1
                else:
                    # 同键不同 digest：该版本键冲突；标记后整个 rid 最终剔除。
                    if not (cur & _TAG_KEY_BAD):
                        stat[key] = cur | _TAG_KEY_BAD
                    self.conflicts += 1

            self._tail = data[pos:]
            return fresh

    def finish(self):
        """结束上报，返回按 rid 升序的 ((rid, version, digest), ...)。"""
        with self._lock:
            self._done = True
            if self._tail:
                # 残尾不足一条定长记录：按一条非法记录计。
                self.rejected += 1
                self._tail = b""
            return self._build_rows()

    def result(self):
        """返回按 rid 升序的 ((rid, version, digest), ...)。"""
        with self._lock:
            return self._build_rows()

    def _build_rows(self):
        # 打包键 (rid<<32)|ver 的数值序就是 (rid, ver) 升序：
        # 同一 rid 的键连续排列，组内最后一个即最大 version。
        # 直接排序键再线性折叠，不再构造 per-rid 汇总字典，压低峰值常驻。
        keys = sorted(self._stat)
        out = []
        append = out.append
        stat = self._stat
        i = 0
        m = len(keys)
        while i < m:
            rid = keys[i] >> 32
            j = i
            bad = False
            while j < m and (keys[j] >> 32) == rid:
                if stat[keys[j]] & _TAG_KEY_BAD:
                    bad = True
                j += 1
            max_key = keys[j - 1]  # 组内键最大 = version 最大
            if not bad:
                slot = stat[max_key]
                append((rid, max_key & _MASK32, slot & _MASK64))
            i = j
        return tuple(out)

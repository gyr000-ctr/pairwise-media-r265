# -*- coding: utf-8 -*-
"""块校验帧流解析组件。

帧与帧首尾相接，帧之间允许夹入任意杂散字节。单帧布局：

    偏移 0        同步字 0x51
    偏移 1        kind，合法范围 1..15
    偏移 2..3     L，小端 16 位，0..max_payload
    偏移 4..7     seq，小端 32 位
    偏移 8..8+L   负载

帧体指从偏移 1 起共 7+L 个字节（kind、L、seq、负载），按 16 字节分块，
末块不足 16 字节时在右侧补零凑满。每个 16 字节块之后紧跟 1 字节块校验，
取该块 16 个字节之和截断到 8 位。因此整帧长度为 1 + ceil((7+L)/16) * 17，
帧内每 17 个字节里有 16 个属于帧体、1 个是校验，负载的字节散在这些 16 字节块中。

调用方把同一段流按任意字节数切成若干块依次交给 feed()，结束后调用 finish()。
feed() 返回本次新判出的帧列表，元素为 (seq, kind, payload)；finish() 返回剩余帧列表。
候选帧的 kind 越界、L 超过 max_payload、或任一 16 字节块的校验对不上，
该候选计入 rejected，且只跳过它自己的同步字、随后从流中继续搜索下一个同步字，
因此同一条流里其余帧照常被接纳；finish() 时仍留在缓冲区里的不足一帧的数据
整体计入一次 rejected。accepted 为累计接纳帧数，rejected 为累计拒绝条数。

本实现是无共享状态的流式状态机：每个解码器实例只保存自己的进位缓冲与计数，
多个线程各持一个实例并发解析各自的流时互不干扰。仅使用 Python 标准库。
"""

SYNC = 0x51
BLOCK = 16                 # 每个帧体块的字节数
CHECKSUM_LEN = 1           # 每个 16 字节块后紧跟 1 字节校验
STRIDE = BLOCK + CHECKSUM_LEN  # 线上一个块单元 = 17 字节
MAX_PAYLOAD = 2048
_HEADER_LEN = 8       # 同步字 + kind + L(2) + seq(4)
_BODY_FIXED = 7       # kind + L(2) + seq(4)
_MAX_KIND = 15
_SYNC_BYTES = bytes((SYNC,))


class BlockFrameDecoder:
    def __init__(self, max_payload=2048):
        # 与只读参照一致：容忍调用方传入可转 int 的上限值。
        self.max_payload = int(max_payload)
        self._buf = b""
        self._done = False
        self.accepted = 0
        self.rejected = 0

    def feed(self, chunk):
        if self._done:
            raise ValueError("finish() 之后不能再接纳数据")
        # 与参照相同的输入契约：只接受字节类对象；其它类型按一条拒绝计，
        # 且不触碰已有进位缓冲、不产出帧。
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            self.rejected += 1
            return []

        buf = self._buf + bytes(chunk)
        out = []
        pos = 0
        n = len(buf)

        while pos < n:
            # 跳过所有非同步字节（杂散字节），直接定位下一个 0x51。
            if buf[pos] != SYNC:
                nxt = buf.find(_SYNC_BYTES, pos + 1, n)
                if nxt < 0:
                    pos = n
                    break
                pos = nxt
                continue

            # 头部至少要有 8 字节（同步字 + kind + L + seq），否则等后续数据。
            if pos + _HEADER_LEN > n:
                break

            kind = buf[pos + 1]
            ln = buf[pos + 2] | (buf[pos + 3] << 8)

            # 结构性字段非法：拒绝该候选，但只前进一个同步字节，
            # 让候选内部可能出现的 0x51 也有机会成为后续候选的起点。
            if kind < 1 or kind > _MAX_KIND or ln > self.max_payload:
                self.rejected += 1
                pos += 1
                continue

            nblk = (_BODY_FIXED + ln + BLOCK - 1) >> 4
            end = pos + 1 + nblk * STRIDE

            # 声明的整帧（含各块校验）尚未到齐：保留从同步字开始的全部字节，
            # 等下一块 feed 拼接后再判，绝不把残片当帧。
            if end > n:
                break

            # 逐块校验：块内 16 字节求和取低 8 位，与紧跟的校验字节比较。
            # 任一一块不符即判定整个候选为伪造/损坏。
            bad = False
            pieces = []
            base = pos + 1
            for _ in range(nblk):
                block = buf[base:base + BLOCK]
                if (sum(block) & 0xFF) != buf[base + BLOCK]:
                    bad = True
                    break
                pieces.append(block)
                base += STRIDE

            if bad:
                self.rejected += 1
                # 关键恢复点：只越过当前同步字，继续在剩余流里找下一个同步字，
                # 因而一个坏块不会吞掉后面的正常帧。
                pos += 1
                continue

            flat = b"".join(pieces)
            seq = (buf[pos + 4]
                   | (buf[pos + 5] << 8)
                   | (buf[pos + 6] << 16)
                   | (buf[pos + 7] << 24))
            out.append((seq, kind, flat[_BODY_FIXED:_BODY_FIXED + ln]))
            self.accepted += 1
            pos = end

        # 只保留尚未判定的后缀（必为空，或从某个同步字开始的不足一帧的残片）。
        self._buf = buf[pos:]
        return out

    def finish(self):
        # 结束输入：置位后拒绝再喂数据；缓冲里若还有残片，整体计一条拒绝，
        # 不尝试把它拼成帧，也不返回任何“剩余帧”。
        self._done = True
        if self._buf:
            self.rejected += 1
            self._buf = b""
        return []

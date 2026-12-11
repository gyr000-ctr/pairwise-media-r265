# -*- coding: utf-8 -*-
"""块校验帧流解析组件（桩）。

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
该候选计入 rejected，且不影响同一条流里其余帧被接纳；
finish() 时仍留在缓冲区里的不足一帧的数据也计入 rejected。
accepted 为累计接纳帧数，rejected 为累计拒绝条数。
"""


class BlockFrameDecoder:
    def __init__(self, max_payload=2048):
        raise NotImplementedError

    def feed(self, chunk):
        """接纳一块字节，返回本次新判出的 (seq, kind, payload) 列表。"""
        raise NotImplementedError

    def finish(self):
        """结束输入，返回剩余帧列表。"""
        raise NotImplementedError

# -*- coding: utf-8 -*-
"""种子语料：块校验帧流（任意切分 + 坏块 + 杂散字节）。"""
import random

SYNC = 0x51
BLOCK = 16
CHK = 17
MAX_PAYLOAD = 2048
KINDS = (1, 2, 3, 5, 8, 15)


def frame_of(payload, kind=1, seq=0):
    body = (bytes((kind,)) + len(payload).to_bytes(2, "little")
            + seq.to_bytes(4, "little") + payload)
    nblk = (len(body) + BLOCK - 1) // BLOCK
    out = bytearray((SYNC,))
    for b in range(nblk):
        part = body[b * BLOCK:(b + 1) * BLOCK]
        if len(part) < BLOCK:
            part = part + b"\x00" * (BLOCK - len(part))
        out += part
        out.append(sum(part) & 0xFF)
    return bytes(out)


def nblocks(payload_len):
    return (7 + payload_len + BLOCK - 1) // BLOCK


def break_block(frame, idx=0):
    """把第 idx 个块的校验字节改坏。"""
    b = bytearray(frame)
    b[1 + idx * CHK + BLOCK] ^= 0x7D
    return bytes(b)


def break_kind(frame, kind=0):
    b = bytearray(frame)
    b[1] = kind
    return bytes(b)


def break_len(frame, ln=60000):
    b = bytearray(frame)
    b[2] = ln & 0xFF
    b[3] = (ln >> 8) & 0xFF
    return bytes(b)


def break_payload(frame, payload_len):
    b = bytearray(frame)
    if payload_len == 0:
        b[8] ^= 0xFF
    else:
        b[8 + payload_len // 2] ^= 0xFF
    return bytes(b)


def clean_stream(seed, nframes=40, lo=0, hi=280):
    rnd = random.Random(seed)
    out = bytearray()
    for _ in range(nframes):
        out += frame_of(rnd.randbytes(rnd.randrange(lo, hi + 1)),
                        rnd.choice(KINDS), rnd.randrange(1 << 32))
    return bytes(out)


def dirty_stream(seed, nframes=24):
    rnd = random.Random(seed)
    parts = []
    for k in range(nframes):
        ln = rnd.randrange(0, 260)
        fr = frame_of(rnd.randbytes(ln), rnd.choice(KINDS), rnd.randrange(1 << 32))
        if k % 5 == 1:
            fr = break_block(fr, rnd.randrange(nblocks(ln)))
        elif k % 5 == 2:
            fr = break_kind(fr, 0)
        elif k % 5 == 3:
            fr = break_len(fr, 60000)
        elif k % 5 == 4:
            fr = break_payload(fr, ln)
        parts.append(fr)
        if k % 7 == 0:
            parts.append(bytes(rnd.randrange(1, SYNC) for _ in range(rnd.randrange(1, 7))))
    return b"".join(parts)


def big_stream(seed, total):
    rnd = random.Random(seed)
    out = bytearray()
    while len(out) < total:
        out += frame_of(rnd.randbytes(rnd.randrange(1200, 1400)),
                        rnd.choice(KINDS), rnd.randrange(1 << 32))
    return bytes(out[:total])


def blocks(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]


def sizes_for(length, step):
    step = max(1, int(step))
    out = []
    left = length
    while left > 0:
        out.append(min(step, left))
        left -= step
    return out

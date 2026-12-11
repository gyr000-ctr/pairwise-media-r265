import sys, threading, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/home/gyr/feedback/uid82282/q25_block_frame_stream')
import cases
from core import BlockFrameDecoder as Our
from core.gold import BlockFrameDecoder as Gold

NTH = 8
SIZE = 2 << 20
streams = [cases.big_stream(100 + t, SIZE) for t in range(NTH)]
blobs = [cases.blocks(d, 4096) for d in streams]

def decode_ours(i):
    d = Our()
    out = []
    for b in blobs[i]:
        out.extend(d.feed(b))
    out.extend(d.finish())
    return out, d.accepted, d.rejected

def decode_gold(i):
    d = Gold()
    out = d.feed(streams[i])
    out.extend(d.finish())
    return out, d.accepted, d.rejected

# sequential reference
seq = [decode_ours(i) for i in range(NTH)]
gold = [decode_gold(i) for i in range(NTH)]
for i in range(NTH):
    assert seq[i] == gold[i], i
    print("stream", i, "frames", seq[i][1], "rej", seq[i][2])

barrier = threading.Barrier(NTH)
def worker(i):
    barrier.wait()
    return decode_ours(i)

t0 = time.perf_counter()
with ThreadPoolExecutor(max_workers=NTH) as ex:
    par = list(ex.map(worker, range(NTH)))
dt = time.perf_counter() - t0
for i in range(NTH):
    assert par[i] == seq[i], ("parallel mismatch", i)
print("8-thread x 2MiB barrier run OK in %.2fs (aggregate %.1f MB/s)"
      % (dt, (NTH * SIZE / 1048576.0) / dt))

# repeated concurrent rounds to shake any shared-state issue
def round_worker(r):
    i = r % NTH
    d = Our()
    for b in blobs[i]:
        d.feed(b)
    d.finish()
    return d.accepted, d.rejected
with ThreadPoolExecutor(max_workers=8) as ex:
    res = list(ex.map(round_worker, range(40)))
for r, (acc, rej) in enumerate(res):
    i = r % NTH
    assert (acc, rej) == (seq[i][1], seq[i][2]), (r, acc, rej)
print("40 repeated concurrent decodes OK")

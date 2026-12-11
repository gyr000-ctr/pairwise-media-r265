import sys, time
sys.path.insert(0, '/home/gyr/feedback/uid82282/q25_block_frame_stream')
import cases
from core.gold import BlockFrameDecoder
data = cases.big_stream(21, 8 << 20)
blobs = cases.blocks(data, 4096)
total = sum(map(len, blobs))
del data
def one():
    d = BlockFrameDecoder()
    for b in blobs:
        d.feed(b)
    d.finish()
ts=[]
for _ in range(5):
    t0=time.perf_counter(); one(); ts.append(time.perf_counter()-t0)
print("gold per-decode times:", ["%.3f"%t for t in ts])
print("gold best MB/s:", total/1048576/min(ts))

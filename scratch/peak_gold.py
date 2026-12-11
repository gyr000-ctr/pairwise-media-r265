import sys, tracemalloc
sys.path.insert(0, '/home/gyr/feedback/uid82282/q25_block_frame_stream')
import cases
from core.gold import BlockFrameDecoder as G
from core.core import BlockFrameDecoder as O
for cls, name in ((G,'gold'), (O,'ours')):
    data = cases.big_stream(21, 8 << 20)
    blobs = cases.blocks(data, 4096)
    del data
    tracemalloc.start()
    dec = cls()
    for b in blobs:
        part = dec.feed(b); del part
    dec.finish()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(name, "peak %.1f KiB" % (peak/1024))

import sys, dis
sys.path.insert(0, '/home/gyr/feedback/uid82282/q25_block_frame_stream')
import core.gold as g
for name in ('__init__', 'feed', 'finish'):
    m = getattr(g.BlockFrameDecoder, name)
    print('\n' + '='*30, name, '='*30)
    dis.dis(m)

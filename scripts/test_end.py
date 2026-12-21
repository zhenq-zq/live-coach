"""Run coach/record.py on a live room and, after N seconds, inject Douyin's "stream ended" message.

usage: test_end.py ROOM N OUTDIR
"""
import gzip, os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'coach'))
import record
from base.messages import PushFrame, Response, ControlMessage, Message

room, after, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]


def inject(bot):
    body = Response(messages_list=[Message(method='WebcastControlMessage',
                                           payload=ControlMessage.serialize(ControlMessage(status=3)))])
    frame = PushFrame(payload_type='msg', payload=gzip.compress(Response.serialize(body)))
    print('--- injecting end-of-stream', flush=True)
    bot._wsOnMessage(bot.ws, PushFrame.serialize(frame))


real_open = record.Collector._wsOnOpen


def on_open(self, ws):
    real_open(self, ws)
    threading.Timer(after, inject, [self]).start()


record.Collector._wsOnOpen = on_open
sys.argv = ['record.py', room, '--seconds', str(after + 60), '--out', out]
record.main()

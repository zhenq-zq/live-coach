"""Run practice.sh like a terminal would, press Ctrl+C after N seconds, report what happened.

usage: test_ctrl_c.py ROOM SECONDS
"""
import os, signal, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
log = os.path.join(ROOT, 'data', 'test', 'ctrl_c.log')
with open(log, 'w') as f:
    p = subprocess.Popen([os.path.join(ROOT, 'practice.sh'), sys.argv[1]], stdout=f, stderr=subprocess.STDOUT,
                         start_new_session=True, env=dict(os.environ, NO_OPEN='1'))
    time.sleep(int(sys.argv[2]))
    os.killpg(p.pid, signal.SIGINT)  # what Ctrl+C does: the whole foreground group
    sent = time.time()
    rc = p.wait(timeout=200)
print('exit', rc, f'finished {time.time() - sent:.0f}s after Ctrl+C')
for line in open(log):
    if any(k in line for k in ('开始录音', '正在收尾', '本场数据', '录完了', '转写完成', '复盘页', '已生成', '内容太少', 'Error', '缺少', '模型不全')):
        print(line.rstrip()[:150])

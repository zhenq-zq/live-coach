"""Run the vendored collector for a fixed time. Data, logs and config go to data/<run>/.

usage: run_trial.py ROOM_ID SECONDS RUN_NAME [--simulate-offline]
--simulate-offline makes the first status query report "not live", to exercise wait-then-start.
"""
import os, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, 'vendor', 'DouyinBarrage')
sys.path.insert(0, VENDOR)
os.environ['PATH'] = os.path.join(ROOT, 'scripts', 'sandbox-bin') + os.pathsep + os.environ['PATH']

room, seconds, name = sys.argv[1], int(sys.argv[2]), sys.argv[3]
run_dir = os.path.join(ROOT, 'data', name)
os.makedirs(run_dir, exist_ok=True)
os.chdir(run_dir)
assert not os.path.exists('cookie.txt'), 'trial must run without a login cookie'
with open('config.yaml', 'w') as f:
    f.write('output_dir: rec\nlive_stop: false\nlive_check_interval: 20\n'
            'barrage: {csv: true, sqlite: true}\nrecord: {enabled: true, format: ts, auto_convert: true}\n')

from service.fetcher import DouyinBarrage

bot = DouyinBarrage(room, config_file=os.path.join(run_dir, 'config.yaml'), log_level='INFO')
if '--simulate-offline' in sys.argv:
    real, calls = bot.query_room_api, []
    def fake():
        info = real()
        if not calls:
            info['status'] = 4
        calls.append(1)
        return info
    bot.query_room_api = fake
timer = threading.Timer(seconds, bot.stop)
timer.start()
start = time.time()
try:
    bot.start()
finally:
    if time.time() - start < seconds:
        timer.cancel()
        bot.stop()

"""Feed the 'ao' URL to the unmodified vendor recorder, to see whether only the URL choice must change."""
import glob, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'vendor', 'DouyinBarrage'))
import requests
from base.utils import USER_AGENTS, extract_ua_version
from service.network import fetch_ttwid, enter_room_api
from service.recorder import DouyinRecorder

room, out = sys.argv[1], sys.argv[2]
ua = USER_AGENTS[3]
s = requests.Session()
s.headers['User-Agent'] = ua
ttwid, _ = fetch_ttwid(s, room, {}, 20)
info = enter_room_api(ttwid, ua, extract_ua_version(ua), room, 20, session=s)
url = json.loads(info['stream_url']['live_core_sdk_data']['pull_data']['stream_data'])['data']['ao']['main']['flv']
os.makedirs(out, exist_ok=True)
if '--no-re' in sys.argv:  # drop ffmpeg's -re pacing, leave everything else as vendored
    real_popen = subprocess.Popen
    subprocess.Popen = lambda cmd, *a, **k: real_popen([c for c in cmd if c != '-re'], *a, **k)
rec = DouyinRecorder(room, 'probe', output_dir=out, session_dir=out)
rec.start(url, {'format': 'ts', 'auto_convert': False})
time.sleep(30)
rec.stop()
if '--no-re' in sys.argv:
    subprocess.Popen = real_popen
for f in glob.glob(os.path.join(out, '*.ts')):
    print(os.path.getsize(f), subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type', '-of', 'compact', f],
        capture_output=True, text=True).stdout.replace('\n', ' ; '))

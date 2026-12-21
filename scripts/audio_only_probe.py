"""Check whether the room's 'ao' stream can be recorded as audio only from the start.

usage: audio_only_probe.py ROOM_ID SECONDS OUT.m4a
"""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'vendor', 'DouyinBarrage'))
import requests
from base.utils import USER_AGENTS, extract_ua_version
from service.network import fetch_ttwid, enter_room_api

room, seconds, out = sys.argv[1], sys.argv[2], sys.argv[3]
ua = USER_AGENTS[3]
s = requests.Session()
s.headers['User-Agent'] = ua
ttwid, _ = fetch_ttwid(s, room, {}, 20)
info = enter_room_api(ttwid, ua, extract_ua_version(ua), room, 20, session=s)
raw = info['stream_url']['live_core_sdk_data']['pull_data']['stream_data']
url = json.loads(raw)['data']['ao']['main']['flv']
assert url.startswith(('http://', 'https://')), 'unexpected stream scheme'
print('url has only_audio=1:', 'only_audio=1' in url)
probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,sample_rate,channels',
                        '-of', 'compact', url], capture_output=True, text=True, timeout=60)
print('streams:', probe.stdout.strip().replace('\n', ' ; '))
os.makedirs(os.path.dirname(out), exist_ok=True)
r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', url, '-t', seconds, '-vn', '-c:a', 'copy', out],
                   capture_output=True, text=True, timeout=int(seconds) * 3 + 60)
print('rc', r.returncode, r.stderr[-300:], 'bytes', os.path.getsize(out) if os.path.exists(out) else 0)

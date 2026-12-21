"""List public rooms that are live now, anonymously (no cookies, no browser)."""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'vendor', 'DouyinBarrage'))
import requests
from base.utils import USER_AGENTS, extract_ua_version
from service.network import fetch_ttwid, enter_room_api

ua = USER_AGENTS[3]
s = requests.Session()
s.headers.update({'User-Agent': ua, 'Accept-Language': 'zh-CN,zh;q=0.9'})
ids = sys.argv[1:]
if not ids:
    html = s.get('https://live.douyin.com/', timeout=20).text
    ids = list(dict.fromkeys(re.findall(r'web_rid\\?":\\?"(\d+)', html)))
    print('page bytes', len(html), 'ids', len(ids))
if ids:
    ttwid, _ = fetch_ttwid(s, ids[0], {}, 20)
    for rid in ids[:25]:
        try:
            info = enter_room_api(ttwid, ua, extract_ua_version(ua), rid, 20, session=s)
            core = info['stream_url'].get('live_core_sdk_data', {}).get('pull_data', {})
            data = json.loads(core.get('stream_data') or '{}').get('data', {})
            print(rid, 'status', info['status'], '|', info['anchor_name'], '|', info['room_title'][:30],
                  '| qualities', sorted(data), '| flv', sorted(info['stream_url'].get('flv_pull_url', {})))
        except Exception as e:
            print(rid, 'ERR', str(e)[:120])

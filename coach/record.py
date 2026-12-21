"""Capture one room as a guest: viewer comments (vendored collector) plus audio only.

usage: record.py ROOM [--seconds N] [--out DIR]

ROOM is the number or full link from live.douyin.com/<number>. Waits for the room to go live,
stops by itself when the stream ends, or on Ctrl+C. Nothing stays running afterwards.
vendor/ is not modified: the three differences from upstream are applied here.
"""
import argparse
import glob
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, 'vendor', 'DouyinBarrage')
sys.path.insert(0, VENDOR)
# the obfuscated signer only ever runs through the no-network sandbox shim
os.environ['PATH'] = os.path.join(ROOT, 'scripts', 'sandbox-bin') + os.pathsep + os.environ['PATH']

import service.fetcher as fetcher  # noqa: E402
from base.output import DataRecorder  # noqa: E402
from service.recorder import DouyinRecorder  # noqa: E402

log = logging.getLogger('coach')
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36')


# ── change 1: take Douyin's audio-only ('ao') stream instead of a video quality ──
def select_audio_url(room_info, **_):
    url = ''
    if room_info.get('status') == 2:
        stream = room_info.get('stream_url') or {}
        raw = '{}'
        try:
            raw = stream['live_core_sdk_data']['pull_data']['stream_data']
            url = json.loads(raw)['data']['ao']['main']['flv']
        except (KeyError, TypeError, ValueError):
            # no 'ao' stream: pull the smallest video one; ffmpeg -vn still keeps audio only
            flv = stream.get('flv_pull_url') or {}
            url = flv.get('SD1') or next(iter(flv.values()), '')
            for quality in ('ld', 'sd', 'md'):
                try:
                    url = json.loads(raw)['data'][quality]['main']['flv'] or url
                    break
                except (KeyError, TypeError, ValueError):
                    continue
            if url:
                log.warning('房间没有纯音频流，改为拉低画质、只取声音')
    ok = url.startswith(('http://', 'https://'))
    return {'is_live': ok, 'record_url': url if ok else '', 'quality': 'ao'}


class AudioRecorder(DouyinRecorder):
    save = True      # False: nothing is written to disk
    pcm_fd = None    # pipe for live captions: 16 kHz mono PCM, set by coach/live.py

    # ── change 2: our own ffmpeg call: no -re (it lost audio), no video ──
    def _start_ffmpeg(self):
        now = datetime.now()
        if not self._session_dir:
            self._session_dir = os.path.join(self._output_dir, self.live_id, now.strftime('%Y%m%d_%H%M'))
        os.makedirs(os.path.join(self._session_dir, 'logs'), exist_ok=True)
        stamp = now.strftime('%Y%m%d_%H%M%S_%f')[:-3]
        self._save_path = os.path.join(self._session_dir, f'audio_{stamp}.ts')
        cmd = ['ffmpeg', '-y', '-v', 'error', '-hide_banner', '-user_agent', UA,
               '-protocol_whitelist', 'http,https,tcp,tls', '-rw_timeout', '15000000', '-i', self._record_url]
        if self.save:
            cmd += ['-map', '0:a:0', '-vn', '-sn', '-dn', '-c:a', 'copy', '-f', 'mpegts', self._save_path]
        if self.pcm_fd is not None:
            cmd += ['-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', '-f', 's16le',
                    '-flush_packets', '1', f'pipe:{self.pcm_fd}']
        self._ffmpeg_log_path = os.path.join(self._session_dir, 'logs', f'ffmpeg_{stamp}.log')
        self._ffmpeg_log_fp = open(self._ffmpeg_log_path, 'w', encoding='utf-8')
        try:
            # own process group, so Ctrl+C reaches us first and ffmpeg is closed cleanly
            self._process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                             stderr=self._ffmpeg_log_fp, start_new_session=True,
                                             pass_fds=() if self.pcm_fd is None else (self.pcm_fd,))
        except OSError as e:
            log.error('启动 ffmpeg 失败: %s', e)
            self._process = None
            return False
        self._start_time = time.time()
        if self.save:
            self._write_timing(self._save_path, spawned=self._start_time)
            log.warning('开始录音 → %s', os.path.relpath(self._save_path, ROOT))
        else:
            log.warning('只听声音出字幕，不保存音频')
        return True

    def stop(self):
        if self.save and self.is_recording:  # a clean stop: the last audio sample is "now"
            self._write_timing(self._save_path, stopped=time.time())
        super().stop()

    @staticmethod
    def _write_timing(audio_path, **values):
        path = os.path.splitext(audio_path)[0] + '.json'
        data = {}
        if os.path.exists(path):
            with open(path) as f:
                data = json.load(f)
        data.update(values)
        with open(path, 'w') as f:
            json.dump(data, f)

    # upstream turns .ts into .mp4; we want .m4a
    def _convert_ts_to_mp4(self):
        to_m4a(self._session_dir)


def to_m4a(session_dir):
    """Remux every finished .ts to .m4a; the .ts is removed only once the .m4a checks out."""
    for ts in sorted(glob.glob(os.path.join(session_dir, 'audio_*.ts'))):
        m4a = ts[:-3] + '.m4a'
        r = subprocess.run(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-i', ts, '-vn', '-c:a', 'copy', m4a],
                           capture_output=True, timeout=600, start_new_session=True)
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', m4a],
                               capture_output=True, text=True, timeout=60, start_new_session=True)
        try:
            duration = float(probe.stdout.strip())
        except ValueError:
            duration = 0.0
        if r.returncode == 0 and duration > 0:
            AudioRecorder._write_timing(ts, duration=duration)
            os.remove(ts)
        else:
            log.warning('转 m4a 失败，保留 %s', os.path.relpath(ts, ROOT))


# ── live prompts: coach/live.py hands us a pipe; each comment goes there the moment it arrives ──
# (upstream writes chat.csv only every 10 s)
_feed, _feed_lock = None, threading.Lock()


def feed(**message):
    if _feed is None:
        return
    try:
        with _feed_lock:
            _feed.write(json.dumps(message, ensure_ascii=False) + '\n')
    except (OSError, ValueError):  # the page process is gone: do not stay behind
        os.kill(os.getpid(), signal.SIGTERM)


def open_feed():
    global _feed
    if 'COACH_FEED_FD' not in os.environ:
        return
    _feed = os.fdopen(int(os.environ['COACH_FEED_FD']), 'w', buffering=1, encoding='utf-8')
    original = DataRecorder.record

    def record(self, msg_type, data):
        original(self, msg_type, data)
        if msg_type == 'chat':
            feed(kind='chat', user_id=str(data.get('user_id', '')), user_name=data.get('user_name', ''),
                 content=data.get('content', ''))

    DataRecorder.record = record


class Collector(fetcher.DouyinBarrage):
    """Upstream collector that ends when the stream it was recording ends."""
    was_live = False

    def _wsOnOpen(self, ws):
        self.was_live = True
        super()._wsOnOpen(ws)
        feed(kind='status', state='采集中', title=self.get_status_dict().get('room_title', '') if _feed else '',
             anchor=self.anchor_name if _feed else '')

    def _save_room_info(self):
        """Skipped: upstream downloads avatar and cover inside the connect callback,
        which stalled comments and recording for ~40 s. We do not need them."""

    def _enter_wait_mode(self):
        if self.was_live:
            log.warning('已下播，结束采集')
            self.stop()
        else:
            log.warning('还没开播，每 %ss 查一次；Ctrl+C 退出', self.config['live_check_interval'])
            feed(kind='status', state='主播尚未开播')
            super()._enter_wait_mode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('room')
    parser.add_argument('--seconds', type=int, default=0, help='stop after N seconds (for tests)')
    parser.add_argument('--out', default=os.path.join(ROOT, 'data', 'sessions'))
    parser.add_argument('--no-audio', action='store_true', help='do not save audio')
    parser.add_argument('--pcm-fd', type=int, help='write 16 kHz PCM for live captions to this descriptor')
    args = parser.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    os.chdir(out)  # upstream reads cookie.txt and writes logs/ relative to here
    if os.path.exists('cookie.txt'):
        sys.exit(f'{out}/cookie.txt 存在：本工具只用游客身份，请先移走它')
    with open('config.yaml', 'w') as f:
        f.write(f'output_dir: {json.dumps(out)}\nlive_stop: true\nlive_check_interval: 20\n'
                'barrage: {csv: true, sqlite: true}\n'
                f'record: {{enabled: {str(not args.no_audio or args.pcm_fd is not None).lower()}, format: ts, '
                'auto_convert: true}\n')

    fetcher.select_stream_url = select_audio_url
    fetcher.DouyinRecorder = AudioRecorder
    # change 3: viewer-count pushes count as "alive", so a quiet room is not reconnected every minute
    fetcher.INTERACTIVE_TYPES = fetcher.INTERACTIVE_TYPES | {'WebcastRoomUserSeqMessage'}

    open_feed()
    AudioRecorder.save, AudioRecorder.pcm_fd = not args.no_audio, args.pcm_fd
    bot = Collector(args.room, config_file=os.path.join(out, 'config.yaml'), log_level='INFO')
    quit_now = threading.Event()

    def on_signal(*_):
        if quit_now.is_set():
            os._exit(130)
        print('\n正在收尾，请稍等（再按一次 Ctrl+C 强制退出）', flush=True)
        quit_now.set()

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)

    worker = threading.Thread(target=bot.start, daemon=True, name='collector')
    worker.start()
    deadline = time.time() + args.seconds if args.seconds else float('inf')
    parent = os.getppid()
    while worker.is_alive() and not quit_now.is_set() and time.time() < deadline:
        if _feed is not None and os.getppid() != parent:  # live.py died without telling us
            break
        time.sleep(0.5)
    bot.stop()
    worker.join(timeout=60)

    session = bot._data_recorder.session_dir if bot._data_recorder and bot.was_live else ''
    if session and os.path.isdir(session):
        session = os.path.abspath(session)
        to_m4a(session)  # covers a recording that ended on its own just before we stopped
        with open(os.path.join(out, 'last_session'), 'w') as f:
            f.write(session)
        print('本场数据:', os.path.relpath(session, ROOT))
    else:
        print('没有录到直播（房间一直没开播，或房间号不对）')


if __name__ == '__main__':
    main()

"""Turn a session's audio into timestamped Chinese sentences with a local FunASR model.

usage: transcribe.py SESSION_DIR [--start "YYYY-MM-DD HH:MM:SS"]
Writes SESSION_DIR/transcript.json: [{t: epoch seconds, end: epoch, file, offset, text}].
--start is only for old recordings that have no timing file next to the audio.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import time

import sandbox

ROOT = sandbox.ROOT
MODELS = os.path.join(ROOT, 'models')


def audio_start(path, fallback):
    """Wall-clock time of the first audio sample."""
    timing = os.path.splitext(path)[0] + '.json'
    if os.path.exists(timing):
        with open(timing) as f:
            d = json.load(f)
        if 'stopped' in d and 'duration' in d:  # we stopped it: the last sample is "then"
            return d['stopped'] - d['duration']
        return d['spawned'] - 1.5  # the stream ended by itself; 1.5 s is the usual start-up burst
    if fallback:
        return time.mktime(time.strptime(fallback, '%Y-%m-%d %H:%M:%S'))
    sys.exit(f'{path} 旁边没有时间文件，请用 --start 指定开始时间')


def worker(session):
    from funasr import AutoModel

    model = AutoModel(model=os.path.join(MODELS, 'asr'), vad_model=os.path.join(MODELS, 'vad'),
                      punc_model=os.path.join(MODELS, 'punc'), device='cpu', ncpu=8,
                      disable_update=True, disable_pbar=True, log_level='ERROR')
    with open(os.path.join(session, 'tmp', 'jobs.json')) as f:
        jobs = json.load(f)
    out = []
    for job in jobs:
        res = model.generate(input=job['wav'], batch_size_s=120, sentence_timestamp=True)
        for s in res[0].get('sentence_info', []):
            out.append({'t': job['start'] + s['start'] / 1000, 'end': job['start'] + s['end'] / 1000,
                        'file': job['file'], 'offset': s['start'] / 1000, 'text': s['text']})
    with open(os.path.join(session, 'transcript.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f'转写完成：{len(out)} 句')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('session')
    parser.add_argument('--start', default='')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    session = os.path.realpath(args.session)
    if args.worker:
        return worker(session)
    tmp = os.path.join(session, 'tmp')
    os.makedirs(tmp, exist_ok=True)
    jobs = []
    for n, m4a in enumerate(sorted(glob.glob(os.path.join(session, '*.m4a')))):
        wav = os.path.join(tmp, f'{n}.wav')
        subprocess.run(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-i', m4a, '-ac', '1', '-ar', '16000', wav],
                       check=True)
        jobs.append({'wav': wav, 'file': os.path.basename(m4a), 'start': audio_start(m4a, args.start)})
    if not jobs:
        sys.exit('这一场没有音频')
    with open(os.path.join(tmp, 'jobs.json'), 'w') as f:
        json.dump(jobs, f)
    sandbox.run(os.path.abspath(__file__), session, session, '--worker')


if __name__ == '__main__':
    main()

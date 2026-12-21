"""Live captions with the local FunASR models. Runs inside the sandbox: no network at all.

usage (by live.py): captions.py MODELS_DIR < pcm
stdin:  16 kHz mono s16le audio
stdout: one JSON object per line: {"type": "ready"}, {"type": "partial", "text"},
        {"type": "final", "text", "start": epoch, "lag": seconds from the sentence's last sample arriving,
         "a", "b": position in the audio in seconds, "spk": voice number or null when not sure}
Audio stays in memory; nothing is written.
"""
import bisect
import json
import os
import queue
import sys
import threading
import time

RATE = 16000
CHUNK_MS = 200
CHUNK = RATE * CHUNK_MS // 1000
MAX_SENTENCE = 10 * RATE     # nobody pauses: cut here so text keeps coming
PARTIAL_EVERY = 1.2          # seconds between "still speaking" updates
END_SILENCE_MS = 500


def main():
    models = sys.argv[1]
    out = os.fdopen(os.dup(1), 'w', buffering=1, encoding='utf-8')
    os.dup2(2, 1)  # library chatter must not end up between our JSON lines

    def emit(**message):
        out.write(json.dumps(message, ensure_ascii=False) + '\n')

    audio = queue.Queue()

    def read():  # keep draining even while a model is busy, so the recording never stalls
        while True:
            data = sys.stdin.buffer.read(CHUNK * 2)
            if not data:
                audio.put(None)
                return
            audio.put((data, time.time()))

    threading.Thread(target=read, daemon=True).start()

    import numpy as np
    from funasr import AutoModel

    quiet = dict(device='cpu', ncpu=4, disable_update=True, disable_pbar=True, log_level='ERROR')
    asr = AutoModel(model=os.path.join(models, 'asr'), punc_model=os.path.join(models, 'punc'), **quiet)
    vad = AutoModel(model=os.path.join(models, 'vad'), max_end_silence_time=END_SILENCE_MS, **quiet)
    asr.generate(input=np.zeros(RATE, dtype=np.float32))  # first call is slow; pay for it now
    voiceprint, voices = None, None
    if os.path.exists(os.path.join(models, 'spk', 'campplus_cn_common.bin')):
        import speakers
        voiceprint = AutoModel(model=os.path.join(models, 'spk'), **quiet)
        voices = speakers.Voices()
    emit(type='ready')

    buffer = np.zeros(0, dtype=np.float32)
    base = 0                       # stream position of buffer[0], in samples
    total = 0
    marks, times = [0], [time.time()]   # sample position -> when it arrived
    start, cache, last_partial = None, {}, 0.0

    def recognise(a, b):
        piece = buffer[max(a - base, 0):max(b - base, 0)]
        if len(piece) < RATE // 3:
            return ''
        result = asr.generate(input=piece)
        return result[0]['text'].strip() if result else ''

    def embed(piece):
        v = voiceprint.generate(input=piece)[0]['spk_embedding'][0].numpy()
        return v / (np.linalg.norm(v) or 1)

    def who(a, b):
        """Which voice said [a, b); None when too short, mixed or unfamiliar."""
        if voiceprint is None:
            return None
        piece = buffer[max(a - base, 0):max(b - base, 0)]
        if len(piece) < speakers.MIN_SECONDS * RATE:
            return None
        if len(piece) >= 5 * RATE:
            half = len(piece) // 2
            if float(embed(piece[:half]) @ embed(piece[half:])) < speakers.MIXED:
                return None
        return voices.judge(embed(piece), len(piece) / RATE)

    def finish(a, b):
        text = recognise(a, b)
        if not text:
            return
        i = min(bisect.bisect_left(marks, b), len(times) - 1)
        arrived_first = times[min(bisect.bisect_left(marks, a), len(times) - 1)]
        spk = who(a, b)
        emit(type='final', text=text, start=round(arrived_first, 2), lag=round(time.time() - times[i], 2),
             a=round(a / RATE, 2), b=round(b / RATE, 2), spk=spk)

    while True:
        item = audio.get()
        if item is None:
            break
        data, arrived = item
        chunk = np.frombuffer(data[:len(data) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768
        if not len(chunk):
            continue
        buffer = np.concatenate([buffer, chunk])
        total += len(chunk)
        marks.append(total)
        times.append(arrived)
        events = vad.generate(input=chunk, cache=cache, is_final=False, chunk_size=CHUNK_MS)
        for begin, end in (events[0]['value'] if events else []):
            if begin >= 0:
                start = begin * RATE // 1000
                last_partial = time.time()
            if end >= 0 and start is not None:
                finish(start, min(end * RATE // 1000, total))
                start = None
                emit(type='partial', text='')
        if start is not None and total - start >= MAX_SENTENCE:
            finish(start, total)
            start = total
            last_partial = time.time()
            emit(type='partial', text='')
        elif start is not None and time.time() - last_partial >= PARTIAL_EVERY and audio.qsize() < 5:
            emit(type='partial', text=recognise(start, total))
            last_partial = time.time()
        # keep only what a sentence can still need
        keep = start if start is not None else max(total - 2 * RATE, 0)
        if keep - base > RATE:
            buffer = buffer[keep - base:]
            base = keep
        if len(marks) > 4000:
            del marks[:2000], times[:2000]
    if start is not None:
        finish(start, total)


if __name__ == '__main__':
    main()

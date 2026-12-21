"""Live prompts: viewer questions appear on a local page as they arrive, each with a structured hint.

usage: live.py [--open] [--port 8765] [--model sonnet]   room, start and stop are on the page
       live.py ROOM [--topic 直播主题] [--no-audio]        start collecting right away
       live.py --feed comments.jsonl                      test: {"delay": s, "who": ..., "text": ...} per line

Listens on 127.0.0.1 only. Runs in the foreground; 退出 on the page, Ctrl+C or closing the window
stops the page, the collector and every claude process, and it quits by itself once nothing is being
collected and no page has been open for 10 minutes. Only comment text with nicknames, ids and long numbers removed is sent to the model.
Live captions are made on this Mac (no network). While the page switch is on, sentences that sound
like a question are sent to the model to judge, and the last ~90 s of caption text goes along with each
hint request so the hint fits the talk (names and numbers removed both times).
Each question card shows what the room itself has said about it (主播回答, kept only when the words it rests
on are found in the captions) and, below, the AI's answer along the same line, made more expert (AI 回答).
Viewer nicknames and the names you give to voices are shown on this page only.
"""
import argparse
import itertools
import json
import os
import queue
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import hint
import sandbox

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'coach', 'web')
MASKED_ID = '111111'
DATA = os.path.join(ROOT, 'data', 'live')
SETTINGS = os.path.join(DATA, 'settings.json')
IDLE_EXIT = 600              # seconds without an open page, while not collecting
VERSIONS = itertools.count(1)
WORKERS = 3
MAX_SILENT_BACKLOG = 30      # comments without question wording waiting for the model
MAX_CALLS_PER_VIEWER = 5     # model calls per viewer per minute (flooding)
MODELS = os.path.join(ROOT, 'models')
CONTEXT_SECONDS, CONTEXT_CHARS = 90, 700
LETTERS = '甲乙丙丁戊己庚辛壬癸'
REASONS = {'brief': '内容过短', 'talk': '属于陈述，并非提问', 'off': '字幕分析已关闭', 'rule': '问候、刷屏或单字', 'repeat': '与刚过滤的内容重复', 'short': '过短且不像提问',
           'flood': '同一观众一分钟内发言过多', 'model': 'AI 判断为闲聊或陈述', 'unclear': '问题指向不明', 'busy': '留言过多，未及处理'}

QUESTION = re.compile(r'[?？]|吗|么|怎|咋|如何|能不能|能否|可不可以|要不要|是不是|有没有|会不会|行不行|好不好|难不难|'
                      r'多少|哪|啥|几[分个道年月天点号]|呢$|吧$|不$|请问|问一下|求问|建议')
NOISE = re.compile(r'^(老师|主播|大家|同学们?)?(好+|晚上好|早上好|中午好|下午好|加油|支持|点赞|关注了?|来了|哈+|嗯+|啊+|哦+|'
                   r'对+|是的?|好的?|谢谢.{0,3}|感谢.{0,3}|厉害|牛+|6+|1+|打卡|报到|上岸)+$')
# generous: only decides whether the newest sentences are worth showing to the model at all
ASKING = re.compile(r'[?？吗呢么啥哪咋怎]|如何|多少|能不能|可不可以|行不行|好不好|要不要|是不是|有没有|会不会')
LISTEN_EVERY = 12            # seconds between two readings of what was said
LISTEN_LINES, CONTEXT_LINES = 30, 14
GATHER_EVERY = 20            # seconds between two updates of what the room has said about the questions
GATHER_CHARS = 12000         # how much of the speech a new question is looked up in
FOLLOW_EVERY = 20            # an AI answer is rewritten for new things the host said at most this often
AHEAD = 5                    # 深度解析 is made before it is asked for, for this many of the most asked questions
AHEAD_EVERY = 90             # and made again for one of them at most this often
POINTS = 4                   # sentences of 主播回答 on one card
UNSURE_NUMBER = re.compile(r'\d|百分之|(?<![数第考英])(?!一(?:天|年|月|个月|分|人|所))[一二三四五六七八九十百千万两]+(分|%|人|元|年|天|个月|月|成|倍|所)')


def scrub(text, names, limit=200):
    text = re.sub(r'[\w.+-]+@[\w-]+(\.\w+)+', '〔邮箱〕', text, flags=re.ASCII)  # before @mentions
    text = re.sub(r'@\S+\s*|\[[^\]]{1,8}\]', '', text)
    for n in sorted(names, key=len, reverse=True):
        text = text.replace(n, '〔昵称〕')
    text = re.sub(r'(?i)(微信|vx|wx|v信|qq|q群|群号|电话|手机)\s*[:：号]?\s*[A-Za-z0-9_-]{5,}', r'\1〔号码〕', text)
    return re.sub(r'\d{7,}', '〔号码〕', text).strip()[:limit]  # 6 digits are major codes (专业代码): keep them


def normalize(text):
    text = re.sub(r'〔昵称〕|[^\w\u4e00-\u9fff]', '', text).lower()
    return re.sub(r'[啊呀吗呢哈哦嘛呐哇啦了]+$', '', text)


def clean(value, limit):
    return re.sub(r'\s+', ' ', value).strip()[:limit] if isinstance(value, str) else ''


def flagged(text, asked=''):
    rest = re.sub(r'\d+', lambda m: '' if m.group() in re.findall(r'\d+', asked) else m.group(), text)  # the viewer's own numbers
    return {'t': text, 'n': bool(UNSURE_NUMBER.search(rest)) and not re.search('未证实|需核实|待核实', text)}


def bare(text):
    return re.sub(r'[^\w\u4e00-\u9fff]|[啊呀呢哈哦嘛呐哇啦呃嗯]', '', text).lower() if isinstance(text, str) else ''


def backed(point, said, also=()):
    """One sentence of 主播回答, kept only if the words it claims to rest on were really said.

    also: the sentences an existing point already rests on, when something is being added to it.
    """
    if not isinstance(point, dict):
        return None
    text, quote = clean(point.get('t'), 60), bare(point.get('quote'))
    ids = [i for i in point.get('lines') or [] if isinstance(i, int) and i in said] \
        if isinstance(point.get('lines'), list) else []
    source = bare(''.join(said[i] for i in ids))
    chars = set(bare(text))
    support = source + bare(''.join(said[i] for i in also if i in said))
    if len(quote) < 6 or quote not in source or not chars or len(chars & set(support)) < len(chars) / 2:
        return None
    return {'t': text, 'quote': clean(point.get('quote'), 40), 'lines': ids}


def fitted(text, limit):
    """One line of the map: short enough to stay one line on the card."""
    text = clean(text, 200)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def mind_map(reply, asked):
    """The model's conclusion and four branches, or None if it is not all there."""
    head, lead = fitted(reply.get('head'), 8), fitted(reply.get('lead'), 42)
    branches = []
    for x in reply.get('branches') if isinstance(reply.get('branches'), list) else []:
        if not isinstance(x, dict) or not isinstance(x.get('lines'), list):
            continue
        label, lines = clean(x.get('label'), 4), [fitted(t, 42) for t in x['lines'] if clean(t, 200)]
        if label and lines:
            branches.append({'k': label, 'lines': lines[:3]})
    ask = fitted(reply.get('ask'), 32)
    if not head or not lead or len(branches) < 4 or not ask:
        return None
    branches = branches[:4]
    branches[3]['lines'] = branches[3]['lines'][:2] + ['收尾反问：' + ask]    # the map ends by asking back
    for branch in branches:
        branch['lines'] = [flagged(t, asked) for t in branch['lines']]
    return {'root': {'h': head, 't': flagged(lead, asked)}, 'branches': branches}


def add_points(shown, raw, said, fresh=None):
    """Grow a card's 主播回答. A sentence on the page never moves: new things go after it, and more about
    the same thing is worked into it where it stands. Returns (points, sentences refused, whether one changed).

    fresh: on a later look, the sentences said since the last one; anything resting only on older
    speech was already weighed then, with the whole talk in view, and is left out."""
    points, refused, reworded = list(shown), 0, False
    for item in raw:
        into = item.get('into') if isinstance(item, dict) else None
        if isinstance(into, int) and 1 <= into <= len(shown):
            old = points[into - 1]
            point = backed(item, said, old['lines'])
            if point and (fresh is None or fresh & set(point['lines'])):
                points[into - 1] = {**point, 'lines': sorted(set(old['lines']) | set(point['lines']))}
                reworded = True
        else:
            point = backed(item, said)
        refused += not point
        if point and fresh is not None and not fresh & set(point['lines']):
            if isinstance(into, int) and 1 <= into <= len(shown):
                points[into - 1] = shown[into - 1]
            continue
        if point and not (isinstance(into, int) and 1 <= into <= len(shown)) and len(points) < POINTS \
                and all(bare(point['t']) != bare(x['t']) for x in points):
            points.append(point)
    if not shown:                   # first look: in the order it was said
        points.sort(key=lambda x: x['lines'][0])
    return points, refused, reworded


class Board:
    def __init__(self, claude, topic, log_path, listener=None, gatherer=None):
        self.claude, self.topic, self.log_path = claude, topic, log_path
        self.listener = listener       # the model that reads speech for questions
        self.gatherer = gatherer       # the model that collects what was said about each question
        self.gathered, self.gathered_at = 0, 0.0    # last sentence it has seen, and when
        self.listened = 0.0
        self.lock = threading.RLock()
        self.jobs = queue.PriorityQueue()
        self.seq = itertools.count(1)
        self.cards = {}          # id -> card
        self.seen = {}           # normalized text -> card id, or 'chat'
        self.names = set()
        self.calls = {}          # viewer -> recent model-call times
        self.feed = []           # every comment received: what became of it
        self.captions = []       # sentences heard; kept in memory only
        self.partial = ''
        self.caption_state = ''
        self.voices = {}         # voice number -> the name the owner gave it ('' = not named)
        self.use_context = True  # send recent captions along with hint requests
        self.ids = itertools.count(1)
        self.stats = {'received': 0}
        self.collector = '连接中'
        self.anchor = ''               # the host's name, for the page only
        self.error = ''
        self.closed = False
        self.version = next(VERSIONS)

    def log(self, **entry):
        entry['at'] = round(time.time(), 2)
        with self.lock, open(self.log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def changed(self):
        self.version = next(VERSIONS)

    def recent(self):
        """What was just said on air, for the model: redacted, newest part kept."""
        since = time.time() - CONTEXT_SECONDS
        said, last = '', None
        for c in self.captions:
            if c['at'] >= since:
                who = '？' if c['spk'] is None else LETTERS[c['spk']]
                said += (f'{who}：' if who != last else '') + c['text']
                last = who
        said += self.partial
        return scrub(said, self.names, limit=20000)[-CONTEXT_CHARS:]

    def chatter(self, limit=40):
        """The latest typed comments, without names, as the model may see them."""
        lines, seen = [], set()
        for f in reversed(self.feed):
            text = scrub(f['text'], self.names)
            if f['why'] not in ('rule', 'repeat', 'short', 'flood') and len(text) >= 4 and text not in seen:
                seen.add(text)
                lines.append({'id': f['id'], 'text': text})
                if len(lines) == limit:
                    break
        return lines[::-1]

    def rename(self, voice, name):
        with self.lock:
            if voice not in self.voices:
                return
            self.voices[voice] = clean(name, 12)
            if len(self.voices[voice]) >= 2:
                self.names.add(self.voices[voice])   # may be a real name: keep it out of what is sent
            self.changed()

    def note(self, text, who, cid=None, why=None, dup=False, name=''):
        """One line in the list of everything received."""
        self.feed = (self.feed + [{'id': next(self.ids), 'at': time.time(), 'text': text, 'who': who,
                                   'cid': cid, 'why': why, 'dup': dup, 'name': name}])[-3000:]
        if why:
            self.log(event='filtered', why=why, text=text)
        self.changed()

    def new_card(self, text, askers, status, obvious, name='', voice=None, **extra):
        cid, now = next(self.seq), time.time()
        ask = {'n': name, 't': text, 'spk': voice}   # names stay on this Mac: only 't' is ever sent
        self.cards[cid] = {'id': cid, 'status': status, 'text': text, 'askers': askers, 'asks': [ask],
                           'created': now, 'updated': now, 'tries': 0, 'obvious': obvious, **extra}
        return cid

    def ask(self, kind, item_id):
        """The owner clicked a filtered comment or a caption sentence: give it a hint."""
        with self.lock:
            items = self.feed if kind == 'comment' else self.captions
            item = next((i for i in items if i['id'] == item_id), None)
            if not item:
                return None
            card = self.cards.get(self.root(item['cid'])) if item['cid'] else None
            if card and card['status'] in ('pending', 'ready', 'failed'):
                return card['id']
            item.update(why=None, dup=False, pending=False)
            if card and card['status'] == 'silent':     # still being judged: the owner has decided
                card.update(status='pending', forced=True, obvious=True)
                self.jobs.put((-1, card['id']))
                self.changed()
                return card['id']
            if kind == 'comment':
                text, askers, name, voice = item['text'], {item['who']}, item['name'], None
            else:
                text, askers, name, voice = scrub(item['text'], self.names), {f"voice:{item['spk']}"}, '', item['spk']
            item['cid'] = self.new_card(text, askers, 'pending', True, name, voice, forced=True, src=kind)
            if kind == 'comment':
                self.seen[normalize(text)] = item['cid']
            self.log(event='asked', card=item['cid'], source=kind, text=text)
            self.jobs.put((-1, item['cid']))
            self.changed()
            return item['cid']

    def caption(self, message):
        with self.lock:
            if message['type'] == 'ready':
                self.caption_state = '在听'
            elif message['type'] == 'partial':
                if self.partial == message['text']:
                    return
                self.partial = message['text']
            else:
                self.partial = ''
                voice = message.get('spk')
                if voice is not None:
                    self.voices.setdefault(voice, '')
                entry = {'id': next(self.ids), 'at': message['start'], 'text': message['text'],
                         'cid': None, 'why': None, 'spk': voice, 'pending': self.use_context}
                if not self.use_context:
                    entry['why'] = 'off'
                self.captions = (self.captions + [entry])[-3000:]
                self.log(event='caption', lag=message['lag'], chars=len(message['text']), spk=voice)  # never the words
            self.changed()

    # ── speech: read in stretches, so a question split over sentences is still found ──
    def listen(self):
        while not self.closed:
            time.sleep(0.5)
            try:
                self.hear()
            except Exception as e:      # never let one bad reply end the listening
                print('读发言时出错:', e, flush=True)

    def hear(self, now=None):
        """Read the sentences not read yet, when there are enough of them or enough time has passed."""
        now = now or time.time()
        with self.lock:
            new = [c for c in self.captions if c.get('pending')][:LISTEN_LINES]
            if not new or self.error or (len(new) < 10 and now - self.listened < LISTEN_EVERY):
                return
            self.listened = now
            if not ASKING.search(''.join(c['text'] for c in new)):
                return self.heard_out(new)
            before = [c for c in self.captions if not c.get('pending') and c['id'] < new[0]['id']][-CONTEXT_LINES:]
            fresh = {c['id'] for c in new}
            lines = [{'id': c['id'], 'who': '？' if c['spk'] is None else LETTERS[c['spk']],
                      'text': scrub(c['text'], self.names), 'new': c['id'] in fresh} for c in before + new]
            known = [c for c in self.cards.values() if c['status'] in ('pending', 'ready', 'failed')]
            known.sort(key=lambda c: c['updated'], reverse=True)
            payload = {'today': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d'), 'topic': self.topic,
                       'lines': lines, 'cards': [{'id': c['id'], 'title': c.get('title') or c['text'][:30]} for c in known[:40]],
                       'comments': [c['text'] for c in self.chatter(20)]}
        try:
            reply = self.listener.ask(payload, timeout=45)
        except hint.Unsafe as e:
            with self.lock:
                self.error = f'已停止生成提示：{e}'
                self.changed()
            return
        except Exception as e:
            with self.lock:
                self.log(event='listen_error', error=str(e)[:200])
                return self.heard_out(new)
        with self.lock:
            found = reply.get('questions')
            for q in found[:5] if isinstance(found, list) else []:
                if isinstance(q, dict):
                    self.spoken(q, {c['id']: c for c in before + new}, fresh)
            self.heard_out(new)

    def heard_out(self, lines):
        for c in lines:
            if c.get('pending'):
                c['pending'] = False
                if c['cid'] is None:
                    c['why'] = 'talk'
        self.changed()

    def spoken(self, q, lines, fresh):
        """One question found in speech: add it to a known card, or make a card that is ready at once."""
        ids = [i for i in q.get('lines') or [] if isinstance(i, int) and i in lines] if isinstance(q.get('lines'), list) else []
        if not any(i in fresh for i in ids):
            return
        said = scrub(''.join(lines[i]['text'] for i in ids), self.names)
        spk = next((lines[i]['spk'] for i in ids if lines[i]['spk'] is not None), None)
        title, now = clean(q.get('question'), 44), time.time()
        same = q.get('same_as')
        target = self.cards.get(self.root(same)) if isinstance(same, int) else None
        if not target or target['status'] not in ('pending', 'ready', 'failed'):
            target = next((c for c in self.cards.values() if c['status'] == 'ready' and title
                           and normalize(c['title']) == normalize(title)), None)
        if target:
            target['askers'].add(f'voice:{spk}')
            target['asks'] = (target['asks'] + [{'n': '', 't': said, 'spk': spk}])[-12:]
            target['updated'] = now
            cid = target['id']
            self.log(event='heard_again', card=cid, text=said)
        else:
            answer = clean(q.get('answer'), 90)
            points = [clean(p, 70) for p in q.get('points') or [] if clean(p, 70)] if isinstance(q.get('points'), list) else []
            if not title or not answer:
                return
            cid = self.new_card(title, {f'voice:{spk}'}, 'ready', True, '', spk, src='caption', title=title,
                                answer=flagged(answer, said), points=[flagged(p, said) for p in points[:3]], ready=now)
            self.cards[cid]['asks'] = [{'n': '', 't': said, 'spk': spk}]
            self.log(event='heard_question', card=cid, title=title, text=said)
        for i in ids:
            if lines[i]['cid'] is None:
                lines[i].update(cid=cid, why=None)

    # ── 主播回答: only what the room itself has said about a question ──
    def gather_loop(self):
        while not self.closed:
            time.sleep(0.5)
            try:
                self.gather()
            except Exception as e:      # never let one bad reply end it
                print('整理主播回答时出错:', e, flush=True)

    def gather(self, now=None):
        """Look new questions up in the whole talk; bring the others up to date with what was said since."""
        now = now or time.time()
        with self.lock:
            if self.error or not self.use_context:
                return
            ready = sorted((c for c in self.cards.values() if c['status'] == 'ready'), key=lambda c: c['updated'], reverse=True)
            cards = [c for c in ready if 'host' not in c and now >= c.get('retry', 0)][:4]
            if cards:
                lines, size = [], 0
                for c in reversed(self.captions):
                    size += len(c['text'])
                    if size > GATHER_CHARS:
                        break
                    lines.append(c)
                lines.reverse()
                if not lines:
                    for card in cards:
                        card['host'] = {'points': [], 'said': [], 'comments': [], 'conflict': ''}
                    return self.changed()
                if not any('host' in c for c in ready):
                    self.gathered = lines[-1]['id']
                upto = heard = None
            else:
                new = [c for c in self.captions if c['id'] > self.gathered][:60]
                cards = [c for c in ready if 'host' in c][:20]
                if not cards or not new or now - self.gathered_at < (GATHER_EVERY if len(new) < 8 else 5):
                    return
                wanted = {i for c in cards for p in c['host']['points'] for i in p['lines']}
                wanted |= {c['id'] for c in [c for c in self.captions if c['id'] < new[0]['id']][-CONTEXT_LINES:] + new}
                lines = [c for c in self.captions if c['id'] in wanted]
                upto, heard = new[-1]['id'], {c['id'] for c in new}
            self.gathered_at = now
            who = {c['id']: '？' if c['spk'] is None else LETTERS[c['spk'] % len(LETTERS)] for c in lines}
            said = {c['id']: scrub(c['text'], self.names) for c in lines}
            comments = self.chatter()
            payload = {'today': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d'), 'topic': self.topic,
                       'cards': [{'id': c['id'], 'question': c['title'],
                                  'have': [{'n': n, 't': p['t']} for n, p in enumerate(c.get('host', {}).get('points', []), 1)]}
                                 for c in cards],
                       'lines': [{'id': i, 'who': who[i], 'text': said[i]} for i in said],
                       'comments': comments}
        try:
            reply = self.gatherer.ask(payload, timeout=60)
            found = {x.get('id'): x for x in reply['cards'] if isinstance(x, dict)}
        except hint.Unsafe as e:
            with self.lock:
                self.error = f'已停止生成提示：{e}'
                self.changed()
            return
        except Exception as e:
            with self.lock:
                self.log(event='gather_error', error=str(e)[:200])
                for card in cards:
                    card['retry'] = time.time() + 30
            return
        with self.lock:
            if upto:
                self.gathered = upto
            typed = {c['id']: c['text'] for c in comments}
            for card in cards:
                got, old = found.get(card['id']), card.get('host')
                if card['status'] != 'ready' or (old and not got):
                    continue
                got = got or {}
                raw = got.get('points') if isinstance(got.get('points'), list) else []
                points, refused, reworded = add_points((old or {}).get('points', []), raw[:POINTS * 2], said, heard)
                if refused:
                    self.log(event='host_unbacked', card=card['id'], dropped=refused)
                ids = sorted({i for p in points for i in p['lines']})
                related = [typed[i] for i in got.get('comments') or [] if isinstance(i, int) and i in typed] \
                    if isinstance(got.get('comments'), list) else []
                card['host'] = {'points': points, 'said': [f'{who[i]}：{said[i]}' for i in ids if i in said][-12:],
                                'comments': list(dict.fromkeys((old or {}).get('comments', []) + related))[-8:],
                                'conflict': (old or {}).get('conflict', '')}
                self.log(event='host', card=card['id'], points=[p['t'] for p in points])
            self.changed()

    # ── AI 回答: the viewer's real question, along the host's own line ──
    def follow_loop(self, claude):
        while not self.closed:
            time.sleep(0.5)
            try:
                self.follow(claude)
            except Exception as e:      # never let one bad reply end it
                print('生成 AI 回答时出错:', e, flush=True)

    def due(self, now):
        """The most asked card whose AI answer was not written for what the host has said by now."""
        waiting = [c for c in self.cards.values() if c['status'] == 'ready' and 'host' in c and not c.get('following')
                   and c.get('ai_for') != [p['t'] for p in c['host']['points']]
                   and now >= c.get('followed', 0) + FOLLOW_EVERY]
        return max(waiting, key=lambda c: (len(c['askers']), c['updated']), default=None)

    def follow_payload(self, card):
        cited = {i for p in card['host']['points'] for i in p['lines']}
        near = {j for i, c in enumerate(self.captions) if c['id'] in cited for j in range(max(0, i - 4), i + 3)}
        near |= {i for i, c in enumerate(self.captions) if -60 <= c['at'] - card['created'] <= 60}
        if not cited:
            near |= set(range(max(0, len(self.captions) - 14), len(self.captions)))
        talk = [{'who': '？' if c['spk'] is None else LETTERS[c['spk'] % len(LETTERS)], 'text': scrub(c['text'], self.names)}
                for i, c in enumerate(self.captions) if i in near][-60:]
        asked = list(dict.fromkeys(a['t'] for a in card['asks']))[-4:]
        theirs = [scrub(f['text'], self.names) for f in self.feed if f['who'] in card['askers']]
        return {'today': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d'), 'topic': self.topic,
                'question': card['title'], 'asked': asked, 'viewer': [t for t in dict.fromkeys(theirs) if t not in asked][-6:],
                'talk': talk, 'host': [p['t'] for p in card['host']['points']],
                'comments': card['host'].get('comments', [])}

    def follow(self, claude, now=None):
        now = now or time.time()
        with self.lock:
            card = None if self.error or not self.use_context else self.due(now)
            if not card:
                return
            card['following'] = True
            said = [p['t'] for p in card['host']['points']]
            payload = self.follow_payload(card)
        reply = None
        try:
            reply = claude.ask(payload, timeout=45)
        except hint.Unsafe as e:
            with self.lock:
                self.error = f'已停止生成提示：{e}'
        except Exception as e:
            with self.lock:
                self.log(event='follow_error', card=card['id'], error=str(e)[:200])
        with self.lock:
            card['following'], card['followed'] = False, time.time()
            if not reply or card['status'] != 'ready':
                return self.changed()
            answer = clean(reply.get('answer'), 90)
            points = [clean(p, 80) for p in reply.get('points') or [] if clean(p, 80)] \
                if isinstance(reply.get('points'), list) else []
            if answer and points:
                asked = card['text']
                card.update(answer=flagged(answer, asked), points=[flagged(p, asked) for p in points[:3]],
                            intent=clean(reply.get('intent'), 60), ai_for=said)
                card['host'] = {**card['host'], 'conflict': clean(reply.get('conflict'), 80) if said else ''}
                self.log(event='follow', card=card['id'], intent=card['intent'], answer=answer,
                         conflict=card['host']['conflict'])
            self.changed()

    # ── carried over a restart ──
    def restore(self, old):
        """Take over what an earlier server was showing (its /state), so that a restart loses nothing."""
        reasons = {label: why for why, label in REASONS.items()}
        with self.lock:
            self.anchor = old.get('anchor', '')
            self.stats.update(old.get('stats', {}))
            self.voices = {int(k): v['name'] for k, v in old.get('voices', {}).items()}
            self.names |= {v for v in self.voices.values() if len(v) >= 2}
            self.names |= {f['name'] for f in old['feed'] if len(f['name']) >= 3 and not QUESTION.search(f['name'])}
            for c in old['cards']:
                askers = {a['n'] for a in c['asks'] if a['n']}
                askers |= {f'kept:{i}' for i in range(c['count'] - len(askers))}
                card = {**{k: c[k] for k in ('id', 'status', 'created', 'updated', 'src', 'asks', 'title')},
                        'text': c['asks'][0]['t'] if c['asks'] else c['title'], 'askers': askers, 'tries': 0, 'obvious': True}
                if c['status'] == 'ready':
                    card.update(answer=c['answer'], points=c['points'])
                    if c.get('host'):
                        card['host'] = c['host']
                    card.update({k: c[k] for k in ('intent', 'ai_for') if c.get(k) is not None})
                    if (c.get('explain') or {}).get('branches'):    # an older shape is made again
                        card['explain'] = c['explain']
                self.cards[card['id']] = card
                if card['status'] == 'pending':
                    self.jobs.put((0, card['id']))
            for f in old['feed']:
                cid = f['card'] if f['card'] in self.cards else None
                why = reasons.get(f['label'], 'model') if f['kind'] == 'out' else None if cid else 'model'
                self.feed.append({'id': f['id'], 'at': f['at'], 'text': f['text'], 'who': f['name'] or f"kept:{f['id']}",
                                  'cid': cid, 'why': why, 'dup': f['kind'] == 'merged', 'name': f['name']})
                if cid or why == 'model':
                    self.seen[normalize(f['text'])] = cid or 'chat'
            for c in old['captions']:
                cid = c['card'] if c['card'] in self.cards else None
                self.captions.append({'id': c['id'], 'at': c['at'], 'text': c['text'], 'spk': c['spk'], 'cid': cid,
                                      'why': reasons.get(c['label']) if c['kind'] == 'out' else None,
                                      'pending': c['kind'] == 'wait' and not cid})
            self.ids = itertools.count(max((x['id'] for x in self.feed + self.captions), default=0) + 1)
            self.seq = itertools.count(max([0, *self.cards, *map(int, old.get('merged', {}))]) + 1)
            self.log(event='restored', cards=len(self.cards), captions=len(self.captions), comments=len(self.feed))
            self.changed()

    def root(self, cid):
        while cid in self.cards and self.cards[cid]['status'] == 'merged':
            cid = self.cards[cid]['into']
        return cid

    # ── incoming ──
    def comment(self, user_id, user_name, content):
        now = time.time()
        with self.lock:
            name = (user_name or '').strip()
            if len(name) >= 3 and not QUESTION.search(name):  # a nickname made of everyday words would blank them
                self.names.add(name)
            who = name if user_id == MASKED_ID else user_id
            text = scrub(content or '', self.names)
            norm = normalize(text)
            self.stats['received'] += 1
            if len(norm) < 2 or NOISE.match(norm) or len(set(norm)) == 1:
                return self.note(text, who, why='rule', name=name)
            known = self.seen.get(norm)
            if known == 'chat':
                return self.note(text, who, why='repeat', name=name)
            if known is not None:
                card = self.cards.get(self.root(known))
                if card:
                    if who not in card['askers']:
                        card['askers'].add(who)
                        card['updated'] = now
                        card['asks'] = (card['asks'] + [{'n': name, 't': text, 'spk': None}])[-12:]
                        self.log(event='same_text', card=card['id'], text=text)
                    return self.note(text, who, cid=known, dup=True, name=name)
            obvious = bool(QUESTION.search(text))
            if not obvious and len(norm) < 4:
                return self.note(text, who, why='short', name=name)
            recent = [t for t in self.calls.get(who, []) if now - t < 60]
            if len(recent) >= MAX_CALLS_PER_VIEWER:
                return self.note(text, who, why='flood', name=name)
            self.calls[who] = recent + [now]
            # 'pending' is shown at once; 'silent' only appears if the model says it is a question
            cid = self.new_card(text, {who}, 'pending' if obvious else 'silent', obvious, name, src='comment')
            self.seen[norm] = cid
            self.log(event='received', card=cid, text=text, obvious=obvious)
            self.jobs.put((0 if obvious else 1, cid))
            self.note(text, who, cid=cid, name=name)
        return None

    # ── model ──
    def work(self):
        while not self.closed:
            try:
                _, cid = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            with self.lock:
                card = self.cards.get(cid)
                if self.error or not card or card['status'] not in ('pending', 'silent'):
                    continue
                if card.get('sent') == card['tries']:       # this attempt is already under way
                    continue
                if card['status'] == 'silent' and (time.time() - card['created'] > 60
                                                   or self.jobs.qsize() > MAX_SILENT_BACKLOG):
                    self.seen.pop(normalize(card['text']), None)
                    card.update(status='dropped', why='busy')
                    self.log(event='skipped_busy', card=cid, text=card['text'])
                    self.changed()
                    continue
                others = [c for c in self.cards.values() if c['id'] < cid and c['status'] in ('pending', 'ready', 'failed')]
                others.sort(key=lambda c: (len(c['askers']), c['updated']), reverse=True)
                payload = {'today': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d'),
                           'topic': self.topic, 'comment': card['text'],
                           'cards': [{'id': c['id'], 'title': c.get('title') or c['text'][:30]} for c in others[:40]]}
                if card.get('forced'):  # the owner picked this line: always answer it
                    payload['force'] = True
                if card['src'] == 'caption':
                    payload['source'] = '直播语音转写，可能有错字'
                card['sent'] = card['tries']
                said = self.recent() if self.use_context else ''
                if said:
                    payload['recent'] = said
                typed = [c['text'] for c in self.chatter(20) if c['text'] != card['text']]
                if typed:
                    payload['comments'] = typed
            try:
                reply = self.claude.ask(payload)
            except hint.Unsafe as e:
                with self.lock:
                    self.error = f'已停止生成提示：{e}'
                    self.changed()
                print(self.error, flush=True)
                continue
            except Exception as e:  # timeout, rate limit, bad JSON: one retry, then show it without a hint
                with self.lock:
                    card['tries'] += 1
                    self.log(event='error', card=cid, error=str(e)[:200])
                    if card['tries'] < 2:
                        self.jobs.put((0, cid))
                    else:
                        card['status'] = 'failed'
                        self.changed()
                continue
            with self.lock:
                self.apply(card, reply)

    def apply(self, card, reply):
        cid, took = card['id'], round(time.time() - card['created'], 2)
        unclear = reply.get('kind') == 'unclear'        # never make up a question, even when asked to
        if unclear or (reply.get('kind') != 'question' and not card.get('forced')):
            absorbed = [c for c in self.cards.values() if c['status'] == 'merged' and c['into'] == cid]
            card.update(status='dropped', why='unclear' if unclear else 'model')
            if unclear:
                self.seen.pop(normalize(card['text']), None)   # the same words may be clear later
            elif card['src'] != 'caption':
                self.seen[normalize(card['text'])] = 'chat'
            if absorbed:  # others were already counted as "the same question": give the first one its own hint
                first = absorbed[0]
                first.update(status='pending', askers=card['askers'] | first['askers'])
                first.pop('sent', None)
                for c in absorbed[1:]:
                    c['into'] = first['id']
                self.jobs.put((0, first['id']))
            self.log(event='unclear' if unclear else 'chat', card=cid, took=took, was_shown=card['obvious'], text=card['text'])
            return self.changed()
        same = reply.get('same_as')
        target = self.cards.get(self.root(same)) if isinstance(same, int) else None
        title = clean(reply.get('question'), 44)          # the question in the model's own clear words
        if not target and title:
            target = next((c for c in self.cards.values() if c['id'] != cid and c['status'] == 'ready'
                           and normalize(c['title']) == normalize(title)), None)
        if target and target['id'] != cid and target['status'] in ('pending', 'ready', 'failed'):
            return self.merge(card, target, took)
        points = [clean(p, 70) for p in reply.get('points') or [] if clean(p, 70)] \
            if isinstance(reply.get('points'), list) else []
        answer = clean(reply.get('answer'), 90)
        if not title or not answer:  # said "same as" something that is gone, or half a reply
            card['tries'] += 1
            if card['tries'] < 2:
                return self.jobs.put((0, cid))
            card['status'] = 'failed'
            return self.changed()
        asked = card['text']
        card.update(status='ready', title=title, answer=flagged(answer, asked),
                    points=[flagged(p, asked) for p in points[:3]], ready=time.time())
        self.log(event='hint', card=cid, took=took, title=title, text=card['text'])
        return self.changed()

    def merge(self, card, target, took):
        target['askers'] |= card['askers']
        target['asks'] = (target['asks'] + card['asks'])[-12:]
        target['updated'] = time.time()
        card.update(status='merged', into=target['id'])
        for c in self.cards.values():
            if c['status'] == 'merged' and c['into'] == card['id']:
                c['into'] = target['id']
        self.log(event='merged', card=card['id'], into=target['id'], took=took, text=card['text'],
                 into_title=target.get('title') or target['text'])
        self.changed()

    # ── the fuller answer, only when the owner asks for it ──
    def explain(self, cid, claude):
        with self.lock:
            card = self.cards.get(self.root(cid))
            if not card or card['status'] != 'ready':
                return '该问题尚未整理完成'
            if card.get('deep_busy') or self.deep_current(card):
                return ''                       # already on its way, or still right
            payload = self.deep_job(card)
            threading.Thread(target=self.run_explain, args=(card, claude, payload), daemon=True).start()
            return ''

    def deep_current(self, card):
        made = card.get('explain') or {}
        return made.get('status') == 'ready' and made.get('for') == [p['t'] for p in (card.get('host') or {}).get('points', [])]

    def deep_job(self, card):
        """What the model needs for one card's fuller answer. One already made stays up until the new one is in."""
        spoken = [p['t'] for p in (card.get('host') or {}).get('points', [])]
        payload = {'today': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d'), 'topic': self.topic,
                   'question': card['title'], 'asked': list(dict.fromkeys(a['t'] for a in card['asks']))[-4:],
                   'answer': card['answer']['t'], 'points': [p['t'] for p in card['points']],
                   'intent': card.get('intent', ''), 'host': spoken}
        typed = (card.get('host') or {}).get('comments', [])
        if typed:
            payload['comments'] = typed
        said = self.recent() if self.use_context else ''
        if said:
            payload['recent'] = said
        card['deep_busy'], card['deep_at'] = True, time.time()
        if (card.get('explain') or {}).get('status') != 'ready':
            card['explain'] = {'status': 'making', 'since': time.time()}
            self.changed()
        return payload

    # ── made ahead: so that a click shows it at once ──
    def ahead_loop(self, claude):
        while not self.closed:
            time.sleep(0.5)
            try:
                self.ahead(claude)
            except Exception as e:      # never let one bad reply end it
                print('预生成深度解析时出错:', e, flush=True)

    def ahead(self, claude, now=None):
        """One at a time, most asked first: the next of the top questions whose fuller answer is missing or old."""
        now = now or time.time()
        with self.lock:
            if self.error or not self.jobs.empty():     # the brief cards come first
                return
            top = sorted((c for c in self.cards.values() if c['status'] == 'ready'),
                         key=lambda c: (len(c['askers']), c['created']), reverse=True)[:AHEAD]
            for card in top:
                spoken = [p['t'] for p in card.get('host', {}).get('points', [])]
                # wait for the brief card to have caught up with the host, or it would be made twice
                settled = not self.use_context or ('host' in card and card.get('ai_for') == spoken)
                if settled and not card.get('deep_busy') and not self.deep_current(card) \
                        and now >= card.get('deep_at', 0) + AHEAD_EVERY:
                    break
            else:
                return
            payload = self.deep_job(card)
        self.run_explain(card, claude, payload)         # in this thread: never two at once

    def run_explain(self, card, claude, payload):
        since, result = time.time(), {'status': 'failed'}
        try:
            reply = claude.ask(payload, timeout=60)
            made = mind_map(reply, card['text'])
            if made:
                result = {'status': 'ready', **made, 'took': round(time.time() - since, 1), 'for': payload['host']}
        except hint.Unsafe as e:
            with self.lock:
                self.error = f'已停止生成提示：{e}'
        except Exception as e:      # timeout, rate limit, bad JSON: the button offers another try
            with self.lock:
                self.log(event='explain_error', card=card['id'], error=str(e)[:200])
        with self.lock:
            card['deep_busy'] = False
            if result['status'] == 'ready' or (card.get('explain') or {}).get('status') != 'ready':
                card['explain'] = result
            if result['status'] == 'ready':
                self.log(event='explained', card=card['id'], took=result['took'], title=card['title'])
            self.changed()

    # ── page ──
    def fate(self, entry):
        """What became of one comment or sentence: (kind, plain words, card to open)."""
        if entry.get('pending'):
            return 'wait', '判断中', None
        if entry['why']:
            return 'out', REASONS[entry['why']], None
        card = self.cards.get(entry['cid'])
        if card and card['status'] == 'merged':
            target = self.cards[self.root(card['id'])]
            if target['status'] != 'dropped':
                return 'merged', '并入「' + (target.get('title') or '前面那一问') + '」', target['id']
            card = target
        if not card or card['status'] == 'dropped':
            return 'out', REASONS[(card or {}).get('why', 'model')], None
        if entry.get('dup'):
            return 'merged', '同一句，并入「' + (card.get('title') or '前面那一问') + '」', card['id']
        if card['status'] == 'silent':
            return 'wait', '判断中', None
        label = {'ready': '已出提示', 'pending': '生成中', 'failed': '提示没生成出来'}[card['status']]
        return 'hint', label, card['id']

    def snapshot(self):
        with self.lock:
            cards, merged = [], {}
            for c in self.cards.values():
                if c['status'] == 'merged':
                    merged[c['id']] = self.root(c['id'])
                elif c['status'] in ('pending', 'ready', 'failed'):
                    view = {k: c.get(k) for k in ('id', 'status', 'created', 'updated', 'answer', 'points', 'src', 'host', 'explain', 'intent', 'ai_for')}
                    typed = [f['text'] for f in self.feed if f['cid'] and self.root(f['cid']) == c['id']]
                    view['comments'] = list(dict.fromkeys(typed + (c.get('host') or {}).get('comments', [])))[-8:]
                    view.update(title=c.get('title') or '', count=len(c['askers']),
                                asks=list({(a['n'], a['t'], a['spk']): a for a in c['asks']}.values())[-6:])
                    cards.append(view)
            feed, tally = [], {'hint': 0, 'merged': 0, 'out': 0, 'wait': 0}
            for entry in self.feed:
                kind, label, cid = self.fate(entry)
                tally[kind] += 1
                feed.append({'id': entry['id'], 'at': entry['at'], 'text': entry['text'], 'kind': kind,
                             'label': label, 'card': cid, 'name': entry['name']})
            captions, heard = [], {'hint': 0, 'merged': 0, 'out': 0, 'wait': 0}
            for c in self.captions:
                kind, label, cid = self.fate(c)
                heard[kind] += 1
                captions.append({'id': c['id'], 'at': c['at'], 'text': c['text'], 'spk': c['spk'], 'kind': kind,
                                 'label': label, 'card': cid})
            feed, captions = feed[-400:], captions[-400:]
            return {'collector': self.collector, 'anchor': self.anchor, 'error': self.error, 'topic': self.topic, 'stats': dict(self.stats),
                    'cards': cards, 'merged': merged, 'feed': feed, 'tally': tally, 'captions': captions, 'heard': heard,
                    'partial': self.partial, 'captionState': self.caption_state,
                    'voices': {k: {'letter': LETTERS[k], 'name': v} for k, v in self.voices.items()}}


def room_id(value):
    value = (value or '').strip()
    link = (re.search(r'[?&](?:live_)?web_rid=(\d+)', value)
            or re.search(r'live\.douyin\.com/([A-Za-z0-9_]+)', value)
            or re.search(r'douyin\.com/(?:[A-Za-z_-]+/)*live/(\d+)', value))
    value = link.group(1) if link else value
    # never starts with '-', so it cannot be read as an option by the collector
    return value if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_]{2,30}', value) else ''


class App:
    def __init__(self, model):
        self.claude = hint.Claude(model=model, size=WORKERS)
        self.explainer = hint.Claude(model=model, size=2, system=hint.EXPLAIN)
        self.ears = hint.Claude(model=model, size=1, system=hint.LISTEN)
        self.notes = hint.Claude(model=model, size=1, system=hint.HOST)
        self.follower = hint.Claude(model=model, size=2, system=hint.FOLLOW)
        self.lock = threading.RLock()
        self.board = None
        self.child = None
        self.leaving = []              # collectors of rooms switched away from, still closing their files
        self.listener = None
        self.running = False
        self.until = 0                 # when this run stops by itself (0 = only by hand)
        self.timer = None
        self.kept = False              # stopped by the time limit: stay up so the questions can still be read
        self.session = 0
        self.boot = secrets.token_hex(4)
        self.version = next(VERSIONS)
        self.page_seen = time.time()
        self.quit = threading.Event()
        try:
            with open(SETTINGS, encoding='utf-8') as f:
                self.settings = json.load(f)
        except (OSError, ValueError):
            self.settings = {'room': '', 'topic': '', 'audio': True}
        self.settings.setdefault('context', True)

    def start(self, room='', topic='', audio=True, feed='', restore=None):
        with self.lock:
            rid = '' if feed else room_id(room)
            if not feed and not rid:
                return '未能识别房间号。请进入该直播间，复制浏览器地址栏中的完整链接，粘贴至输入框后点击“开始”。'
            if self.running:            # switching rooms: end the old collector, its data stays where it is
                if rid and rid == self.settings.get('room') and self.child and self.child.poll() is None:
                    return '该房间正在采集中'
                if self.child and self.child.poll() is None:
                    self.child.send_signal(signal.SIGINT)
                    self.leaving.append(self.child)
                self.child = None
            self.close_board()
            self.clear_limit()
            self.kept = False
            out = os.path.join(DATA, datetime.now().strftime('%Y%m%d_%H%M%S'))
            os.makedirs(out, exist_ok=True)
            board = self.board = Board(self.claude, clean(topic, 40), os.path.join(out, 'log.jsonl'), self.ears, self.notes)
            board.use_context = self.settings['context']
            if restore:
                board.restore(restore)
            self.session += 1
            self.running = True
            for _ in range(WORKERS):
                threading.Thread(target=board.work, daemon=True).start()
            threading.Thread(target=board.listen, daemon=True).start()
            threading.Thread(target=board.gather_loop, daemon=True).start()
            for _ in range(2):
                threading.Thread(target=board.follow_loop, args=(self.follower,), daemon=True).start()
            threading.Thread(target=board.ahead_loop, args=(self.explainer,), daemon=True).start()
            if feed:
                threading.Thread(target=self.read_test_feed, args=(board, feed), daemon=True).start()
                return ''
            self.settings.update(room=rid, topic=board.topic, audio=bool(audio))
            self.save_settings()
            r, w = os.pipe()
            cmd = [sys.executable, os.path.join(ROOT, 'coach', 'record.py'), rid, '--out', out]
            if not audio:
                cmd.append('--no-audio')
            heard = self.start_captions(board, out)
            if heard:
                cmd += ['--pcm-fd', str(heard)]
            self.child = subprocess.Popen(cmd, pass_fds=(w, heard) if heard else (w,),
                                          env=dict(os.environ, COACH_FEED_FD=str(w)), start_new_session=True)
            os.close(w)
            if heard:
                os.close(heard)
            if shutil.which('caffeinate'):      # keep the Mac awake only while something is being collected
                subprocess.Popen(['caffeinate', '-i', '-w', str(self.child.pid)])
            threading.Thread(target=self.read_collector, args=(board, r, self.child), daemon=True).start()
            return ''

    def start_captions(self, board, out):
        """Start the local speech model; return the descriptor the collector should write audio to."""
        if not all(os.path.exists(os.path.join(MODELS, m, 'model.pt')) for m in ('asr', 'vad', 'punc')):
            board.caption_state = '缺少语音模型，无法生成字幕'
            return None
        board.caption_state = '正在加载语音模型'
        work = os.path.join(out, 'asr')
        cmd, env, home = sandbox.command(os.path.join(ROOT, 'coach', 'captions.py'), work, MODELS)
        with open(os.path.join(out, 'captions.log'), 'w') as errors:
            model = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                     env=env, cwd=home, start_new_session=True)
        self.listener = model
        audio_in, audio_out = os.pipe()

        def relay():  # if the model dies, keep draining so the collector's ffmpeg never blocks
            alive = True
            with os.fdopen(audio_in, 'rb', buffering=0) as source:
                while data := source.read(6400):
                    if alive:
                        try:
                            model.stdin.write(data)
                            model.stdin.flush()
                        except (OSError, ValueError):
                            alive = False
            try:
                model.stdin.close()
            except OSError:
                pass

        def hear():
            for line in model.stdout:
                try:
                    board.caption(json.loads(line))
                except (ValueError, KeyError):
                    pass
            model.wait()
            shutil.rmtree(work, ignore_errors=True)  # only the model's scratch directory
            with board.lock:
                board.caption_state = '字幕已停止' if model.returncode == 0 else '字幕出错，详见本场 captions.log'
                board.partial = ''
                board.changed()

        threading.Thread(target=relay, daemon=True).start()
        threading.Thread(target=hear, daemon=True).start()
        return audio_out

    def clear_limit(self):
        if self.timer:
            self.timer.cancel()
        self.timer, self.until = None, 0

    def limit(self, minutes):
        """Stop the current run by itself after this long; what was worked out stays on the page."""
        with self.lock:
            if not self.running or not 0 < minutes <= 600:
                return '当前未在采集' if not self.running else '时长须在 1 至 600 分钟之间'
            self.clear_limit()
            self.until = time.time() + minutes * 60
            self.timer = threading.Timer(minutes * 60, self.expire, [self.session, minutes])
            self.timer.daemon = True
            self.timer.start()
            return ''

    def expire(self, session, minutes):
        with self.lock:
            if session != self.session or not self.running:
                return
            self.kept = True
            if self.board:
                self.board.ended = f'到 {minutes:g} 分钟，已自动停止'
            print(time.strftime('%H:%M:%S'), f'到 {minutes:g} 分钟，自动停止采集', flush=True)
            self.stop()

    def stop(self):
        with self.lock:
            self.clear_limit()
            child = self.child
            if self.board and self.running:
                self.board.collector = '正在停止…' if child and child.poll() is None else getattr(self.board, 'ended', '已停止')
                self.board.changed()
            if not child or child.poll() is not None:
                self.running = False
                return
        child.send_signal(signal.SIGINT)  # it closes the recording, then read_collector sees the end

    def save_settings(self):
        with open(SETTINGS, 'w', encoding='utf-8') as f:
            json.dump(self.settings, f, ensure_ascii=False)

    def set_context(self, on):
        with self.lock:
            self.settings['context'] = on
            self.save_settings()
            if self.board:
                self.board.use_context = on
                self.board.changed()
            self.version = next(VERSIONS)

    def ask(self, kind, item_id):
        board = self.board
        return board.ask(kind, item_id) if board and kind in ('comment', 'caption') else None

    def close_board(self):
        if self.board:
            self.board.closed = True

    def read_collector(self, board, fd, child):
        connected = False
        with os.fdopen(fd, encoding='utf-8') as feed:
            for line in feed:
                try:
                    e = json.loads(line)
                    if e['kind'] == 'chat':
                        board.comment(e.get('user_id'), e.get('user_name'), e.get('content'))
                        continue
                    connected = connected or e['state'] == '采集中'
                    with board.lock:
                        board.collector = e['state']
                        board.anchor = clean(e.get('anchor'), 30) or board.anchor
                        if e.get('title') and not board.topic:
                            board.topic = clean(e['title'], 40)
                        board.changed()
                except (ValueError, KeyError) as err:
                    print('忽略一条无法解析的采集数据:', err, flush=True)
        child.wait()
        with self.lock:
            if child is self.child:     # an old room's collector ending says nothing about the new one
                self.running = False
        with board.lock:
            board.collector = getattr(board, 'ended', '已停止') if connected else '连接失败：请确认房间号及开播状态'
            board.changed()

    def read_test_feed(self, board, path):
        with board.lock:
            board.collector = '测试数据'
            board.changed()
        with open(path, encoding='utf-8') as f:
            for line in f:
                e = json.loads(line)
                time.sleep(e.get('delay', 0))
                if board.closed or not self.running:
                    return
                if 'caption' in e:  # stands in for the speech model
                    board.caption_state = '在听'
                    board.caption({'type': 'final', 'text': e['caption'], 'start': time.time(), 'lag': 0,
                                   'spk': e.get('spk')})
                    continue
                board.comment(e['who'], e['who'], e['text'])

    def state(self):
        with self.lock:
            board = self.board
            v = f"{self.boot}.{self.session}.{board.version if board else self.version}.{int(self.running)}{int(self.settings['context'])}.{int(self.until)}"
            out = {'app': 'live-coach', 'boot': self.boot, 'v': v, 'session': self.session, 'running': self.running,
                   'settings': self.settings, 'until': self.until}
        out.update(board.snapshot() if board else {'collector': '未开始', 'anchor': '', 'error': '', 'topic': '', 'cards': [],
                                                   'merged': {}, 'feed': [], 'captions': [], 'partial': '',
                                                   'captionState': '', 'voices': {}, 'stats': {'received': 0},
                                                   'tally': {'hint': 0, 'merged': 0, 'out': 0, 'wait': 0},
                                                   'heard': {'hint': 0, 'merged': 0, 'out': 0, 'wait': 0}})
        return out

    def close(self):
        self.stop()
        for child in [*self.leaving, self.child]:
            if child and child.poll() is None:
                try:
                    child.wait(timeout=90)
                except subprocess.TimeoutExpired:
                    child.kill()
        if self.listener and self.listener.poll() is None:
            self.listener.kill()
        self.close_board()
        self.claude.close()
        self.explainer.close()
        self.ears.close()
        self.notes.close()
        self.follower.close()


FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css')}


def handler(app, port, token):
    hosts = (f'127.0.0.1:{port}', f'localhost:{port}')

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # a web page elsewhere can point a hostname at 127.0.0.1; only answer to our own name
            if self.headers.get('Host') not in hosts:
                return self.send(403, b'', 'text/plain')
            path, _, query = self.path.partition('?')
            if path == '/state':
                app.page_seen = time.time()
                state = app.state()
                if query == f"v={state['v']}":
                    return self.send(204, b'', 'text/plain')
                return self.json(state)
            if path in FILES:
                name, kind = FILES[path]
                with open(os.path.join(WEB, name), 'rb') as f:
                    body = f.read()
                return self.send(200, body.replace(b'__TOKEN__', token.encode()), kind)
            return self.send(404, b'', 'text/plain')

        def do_POST(self):
            # only our own page can start or stop anything: other sites cannot set this header unasked
            if (self.headers.get('Host') not in hosts or self.headers.get('X-Coach-Token') != token
                    or self.headers.get('Origin') not in (None, *(f'http://{h}' for h in hosts))):
                return self.send(403, b'', 'text/plain')
            try:
                length = int(self.headers.get('Content-Length', 0))
                data = json.loads(self.rfile.read(min(length, 4096)) or b'{}')
                if self.path == '/start':
                    return self.json({'error': app.start(str(data.get('room', '')), str(data.get('topic', '')),
                                                         bool(data.get('audio', True)))})
                if self.path == '/rename':
                    if app.board:
                        app.board.rename(int(data.get('spk', -1)), str(data.get('name', '')))
                    return self.json({'error': ''})
                if self.path == '/context':
                    app.set_context(bool(data.get('on')))
                    return self.json({'error': ''})
                if self.path == '/ask':
                    card = app.ask(str(data.get('kind')), int(data.get('id', 0)))
                    return self.json({'card': card, 'error': '' if card else '该条内容已不存在'})
                if self.path == '/explain':
                    board = app.board
                    return self.json({'error': board.explain(int(data.get('id', 0)), app.explainer) if board else '该问题已不存在'})
                if self.path == '/limit':
                    return self.json({'error': app.limit(float(data.get('minutes', 0)))})
                if self.path == '/stop':
                    app.stop()
                    return self.json({'error': ''})
                if self.path == '/quit':
                    print(time.strftime('%H:%M:%S'), '页面点了“退出”', flush=True)
                    app.quit.set()
                    return self.json({'error': ''})
            except (ValueError, AttributeError):
                return self.send(400, b'', 'text/plain')
            return self.send(404, b'', 'text/plain')

        def json(self, value):
            self.send(200, json.dumps(value, ensure_ascii=False).encode(), 'application/json')

        def send(self, code, body, kind):
            self.send_response(code)
            self.send_header('Content-Type', f'{kind}; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; "
                                                        "connect-src 'self'; form-action 'none'; frame-ancestors 'none'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def open_page(url):
    if subprocess.run(['open', '-a', 'ego lite', url], capture_output=True).returncode:
        subprocess.run(['open', url])


def already_ours(port):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/state', timeout=2) as r:
            return json.load(r).get('app') == 'live-coach'
    except (OSError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('room', nargs='?')
    parser.add_argument('--topic', default='', help='直播主题，帮助判断问题（默认用房间标题）')
    parser.add_argument('--no-audio', action='store_true', help='只收留言，不录声音')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--model', default='sonnet')
    parser.add_argument('--open', action='store_true', help='open the page in the browser')
    parser.add_argument('--feed', help='test comments file instead of a room')
    args = parser.parse_args()
    url = f'http://127.0.0.1:{args.port}'
    if already_ours(args.port):  # double-clicked twice: just show the running one
        print('已经开着了:', url)
        if args.open:
            open_page(url)
        return

    os.makedirs(DATA, exist_ok=True)
    app = App(args.model)
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(app, args.port, secrets.token_urlsafe(24)))
    except OSError:
        app.close()
        sys.exit(f'端口 {args.port} 被别的程序占用，用 --port 换一个')
    server.daemon_threads = True
    def leave(number, _):        # say why, so a stopped server can be explained later
        print(time.strftime('%H:%M:%S'), '收到信号', signal.Signals(number).name, flush=True)
        app.quit.set()

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        if sig != signal.SIGHUP or signal.getsignal(sig) != signal.SIG_IGN:     # leave nohup in charge
            signal.signal(sig, leave)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    resume = os.path.join(DATA, 'resume.json')  # a saved /state: carry it on in the same room, once
    old = None
    if not args.feed and not args.room and os.path.exists(resume) and time.time() - os.path.getmtime(resume) < 600:
        with open(resume, encoding='utf-8') as f:
            old = json.load(f)
        os.replace(resume, resume + '.used')
        problem = app.start(old['settings']['room'], old['settings'].get('topic', ''), old['settings']['audio'], restore=old)
        if problem:
            print(problem)
    elif args.feed or args.room:
        problem = app.start(args.room, args.topic, not args.no_audio, feed=args.feed or '')
        if problem:
            print(problem)
    print(f'\n实时提示页: {url}   （页面上点“退出”或按 Ctrl+C 停止）', flush=True)
    if args.open and not old:    # after a restart the page is already open and reloads itself
        open_page(url)
    while not app.quit.wait(1):
        if not app.running and time.time() - app.page_seen > (12 * 3600 if app.kept else IDLE_EXIT):
            print('页面关了很久且没有在采集，自动退出')
            break
    print('\n正在停止…', flush=True)
    server.shutdown()
    app.close()
    print('已停止，没有进程留在后台。')


if __name__ == '__main__':
    main()

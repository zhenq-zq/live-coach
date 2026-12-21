"""Print one session's question comments and transcript with viewer names, ids and long numbers removed.

usage: deidentify.py SESSION_DIR
This is the only text that may be shown to a cloud model, and only when the owner has agreed.
"""
import csv, json, os, re, sys

import report

session = sys.argv[1]
with open(os.path.join(session, 'chat.csv'), encoding='utf-8-sig') as f:
    names = {r['user_name'].strip() for r in csv.DictReader(f)}
# longest first; very short or generic names would blank ordinary words
names = sorted((n for n in names if len(n) >= 3), key=len, reverse=True)


def scrub(text):
    for n in names:
        text = text.replace(n, '〔昵称〕')
    return re.sub(r'\d{7,}', '〔号码〕', text)


with open(os.path.join(session, 'transcript.json'), encoding='utf-8') as f:
    speech = json.load(f)
t0 = speech[0]['t'] - speech[0]['offset']
who = {}
print('## 提问留言（分:秒 观众序号 内容）')
for c in report.load_comments(session):
    n = who.setdefault(c['who'], len(who) + 1)
    s = int(c['t'] - t0)
    print(f"{s // 60:02d}:{s % 60:02d} v{n} {scrub(c['text'])}")
print('\n## 主播语音转写')
block, start = '', None
for s in speech:
    start = s['offset'] if start is None else start
    block += s['text']
    if len(block) >= 120:
        print(f'[{int(start) // 60:02d}:{int(start) % 60:02d}] {scrub(block)}')
        block, start = '', None
if block:
    print(f'[{int(start) // 60:02d}:{int(start) % 60:02d}] {scrub(block)}')

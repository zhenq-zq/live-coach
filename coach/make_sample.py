"""Build the hand-curated sample page for one session (wording chosen by an AI model from the
de-identified text; quotes are cut from transcript.json by time, never retyped).

usage: make_sample.py SESSION_DIR OUT_DIR
"""
import json
import os
import sys

import report

session, out = sys.argv[1], sys.argv[2]
with open(os.path.join(session, 'transcript.json'), encoding='utf-8') as f:
    speech = json.load(f)


def quote(start, end):
    part = [s for s in speech if start <= s['offset'] <= end]
    return ''.join(s['text'] for s in part), report.clock(part[0]['offset'])


q1, t1 = quote(24, 44)
q2, t2 = quote(336, 345.5)
q3, t3 = quote(520.5, 534.5)
tic = q1.count('同学')
page = f'''# 样例：一页直播复盘

考研数学刚考完的公开答疑直播（大森老师讲考研），北京时间 12 月 20 日 11:45 起 15 分钟。提问留言 134 条，来自 118 人。
引文是机器转写原样，有错字，以录音为准。归类和意见由 AI 模型根据去掉昵称、ID 的文字整理。

## 第 1 格　数二今年难不难？（30 人问）
观众原话：“数二难不难”“数二今年难不难”“不是数二到底难不难呀”

> {q1}

录音 {t1} 起

## 第 2 格　数一今年难不难？（25 人问）
观众原话：“数一难不难”“数一比25难吗”“今年数一难度咋样”

> {q2}

录音 {t2} 起

## 第 3 格　数三什么难度？（8 人问）
观众原话：“数三什么难度”“数三难不难”“今年数三难吗”

> {q3}

录音 {t3} 起

## 问了但没接住
396（5 人问）、英语二（2 人问）：这 15 分钟的转写里没找到回答。

## 最该改的一条（针对第 1 格）
**说话毛病：拿“同学们”垫话。** 上面数二这段引文里“同学”出现 {tic} 次，整场 15 分钟出现 154 次，结论被切得很碎。
提示：称呼只在换话题时叫一次；想词的时候停半秒，不用任何词去填。
'''
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, '一页复盘.md'), 'w', encoding='utf-8') as f:
    f.write(page)
report.write_html(out, page)
print(page)

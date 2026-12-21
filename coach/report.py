"""One Chinese page per session, produced entirely on this Mac: the three most asked questions,
what the host said about each, and one thing to fix in one answer.

usage: report.py SESSION_DIR
Reads chat.csv + transcript.json, writes 一页复盘.md and 一页复盘.html next to them.
No viewer names or ids are written to the page.
"""
import argparse
import csv
import html
import json
import os
import re
import time

import sandbox

ROOT = sandbox.ROOT
QUESTION = re.compile(r'[?？]|吗|么|怎|如何|能不能|可不可以|要不要|是不是|有没有|多少|哪|咋|难不难|呢$|几|啥|何时|能否|会不会|行不行|好不好|请问')
MASKED_ID = '111111'
FILLERS = ['就是', '然后', '这个', '那个', '对吧', '是吧', '啊', '呃', '嗯', '的话',
           '同学', '家人们', '宝子', '明白了没有', '对不对']
CUES = {
    '出处': r'官网|研招|文件|通知|政策|数据|根据|公布|发布|报告|大纲|简章|规定',
    '例子': r'比如|例如|举个|打个比方|像我|有个|有一个|我之前|我当时|我们.{0,4}学生',
    '边界': r'如果|要是|除非|不一定|看情况|取决于|分情况|因.{0,2}而异|但是.{0,10}(不|别)|前提',
}
HINTS = {
    '结论': '开头没有先给判断。下次第一句先说“能/不能/看哪一条”，再解释。',
    '出处': '没说依据是哪来的。关键判断后补一句“哪年的、哪份通知或数据”。',
    '例子': '只有道理没有实例。挑一个真实的学校、分数或学生情况说一遍。',
    '边界': '没说什么情况下不适用。补一句“如果你是……，就不是这样”。',
}


def load_comments(session):
    rows, seen = [], set()
    with open(os.path.join(session, 'chat.csv'), encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            text = re.sub(r'@\S+\s*|\[[^\]]{1,8}\]', '', r['content']).strip()
            # guests get one shared fake id in some rooms; the masked nickname is the best we have
            who = r['user_name'] if r['user_id'] == MASKED_ID else r['user_id']
            if len(text) >= 5 and QUESTION.search(text) and (who, text) not in seen:
                seen.add((who, text))
                t = time.mktime(time.strptime(r['time'], '%Y-%m-%d %H:%M:%S'))
                rows.append({'t': t, 'who': who, 'text': text})
    return rows


def embedder():
    import torch
    from transformers import AutoModel, AutoTokenizer

    path = os.path.join(ROOT, 'models', 'embed')
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, local_files_only=True, use_safetensors=True).eval()

    def embed(texts):
        out = []
        with torch.no_grad():
            for i in range(0, len(texts), 64):
                batch = tok(texts[i:i + 64], padding=True, truncation=True, max_length=512, return_tensors='pt')
                vec = model(**batch).last_hidden_state[:, 0]
                out.append(torch.nn.functional.normalize(vec, dim=1))
        return torch.cat(out).numpy()
    return embed


def top_questions(comments, embed, n=3):
    from sklearn.cluster import AgglomerativeClustering

    vec = embed([c['text'] for c in comments])
    if len(comments) > 1:
        labels = AgglomerativeClustering(n_clusters=None, distance_threshold=0.32, metric='cosine',
                                         linkage='average').fit_predict(vec)
    else:
        labels = [0]
    groups = []
    for label in set(labels):
        idx = [i for i, x in enumerate(labels) if x == label]
        centre = vec[idx].mean(0)
        best = max(idx, key=lambda i: float(vec[i] @ centre))
        groups.append({'text': comments[best]['text'], 'centre': vec[best], 'count': len(idx),
                       'askers': len({comments[i]['who'] for i in idx}),
                       'first': min(comments[i]['t'] for i in idx), 'last': max(comments[i]['t'] for i in idx)})
    groups.sort(key=lambda g: (-g['askers'], -g['count'], g['first']))
    return groups[:n]


def passages(sentences, length=130):
    """Stretches of about `length` characters starting at every sentence (ASR sentences are very short)."""
    for i in range(len(sentences)):
        part, n = [], 0
        for s in sentences[i:]:
            part.append(s)
            n += len(s['text'])
            if n >= length or s['file'] != sentences[i]['file']:
                break
        yield {'t': part[0]['t'], 'end': part[-1]['end'], 'file': part[0]['file'],
               'offset': part[0]['offset'], 'text': ''.join(x['text'] for x in part)}


def overlap(question, passage):
    """Share of the question's two-character pieces that the passage also says: keeps a question
    about one subject from being matched to talk about its neighbour."""
    text = re.sub(r'[^\w]', '', question)
    pieces = {text[i:i + 2] for i in range(len(text) - 1)}
    return sum(p in passage for p in pieces) / max(len(pieces), 1)


def find_answer(question, candidates, vectors, used):
    """Most similar passage spoken after the question first showed up (hosts answer with a lag)."""
    window = [i for i, p in enumerate(candidates)
              if question['first'] - 20 <= p['t'] <= question['last'] + 240
              and not any(p['t'] < end and start < p['end'] for start, end in used)]
    if not window:
        return None
    def score_of(i):
        return float(vectors[i] @ question['centre']) + 0.3 * overlap(question['text'], candidates[i]['text'])

    best = max(window, key=score_of)
    score = score_of(best)
    if score < 0.45:
        return None
    used.append((candidates[best]['t'], candidates[best]['end']))
    return dict(candidates[best], score=score)


def one_fix(answer):
    text = answer['text']
    total = max(len(text), 1)
    counts = {w: text.count(w) for w in FILLERS}
    word, n = max(counts.items(), key=lambda kv: kv[1])
    density = sum(counts.values()) * 100 / total
    head = text[:25]
    missing = [k for k, pattern in CUES.items() if not re.search(pattern, text)]
    if density >= 6:
        return '说话毛病', f'口头词太密（约每百字 {density:.0f} 个，最多的是“{word}” {n} 次）。说到这里时停一下，别用它填空。'
    if not re.search(r'能|不能|可以|不可以|建议|不用|需要|是|不是|会|不会', head):
        return '结论', HINTS['结论']
    for key in ('出处', '边界', '例子'):
        if key in missing:
            return key, HINTS[key]
    return '说话毛病', f'结论、出处、例子、边界的提示词都有；留意“{word}”出现了 {n} 次。'


def clock(seconds):
    return f'{int(seconds) // 60:02d}:{int(seconds) % 60:02d}'


def render(session, items, fix, note):
    lines = ['# 直播复盘（一页）', '', note, '']
    for i, (q, a) in enumerate(items, 1):
        lines += [f'## {i}. {q["text"]}', f'{q["askers"]} 人问过 · 共 {q["count"]} 条', '']
        if a:
            lines += [f'> {a["text"]}', '', f'录音 {a["file"]} 第 {clock(a["offset"])} 起（机器转写，可能有错字）', '']
        else:
            lines += ['没有找到对应的回答。', '']
    if fix:
        lines += ['## 最该改的一条', f'针对第 {fix[0]} 问 · **{fix[1]}**：{fix[2]}', '']
    md = '\n'.join(lines)
    with open(os.path.join(session, '一页复盘.md'), 'w', encoding='utf-8') as f:
        f.write(md)
    write_html(session, md)


def write_html(session, md):
    body = []
    for line in md.split('\n'):
        e = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', html.escape(line, quote=False))
        if e.startswith('## '):
            body.append(f'<h2>{e[3:]}</h2>')
        elif e.startswith('# '):
            body.append(f'<h1>{e[2:]}</h1>')
        elif e.startswith('&gt; '):
            body.append(f'<blockquote>{e[5:]}</blockquote>')
        elif e:
            body.append(f'<p>{e}</p>')
    page = ('<!doctype html><meta charset="utf-8"><title>直播复盘</title><style>'
            'body{font:14px/1.6 -apple-system,"PingFang SC",sans-serif;max-width:760px;margin:14px auto;padding:0 20px}'
            'h1{font-size:20px;margin:6px 0}h2{font-size:16px;margin:12px 0 2px}p{margin:3px 0;color:#555}'
            'blockquote{margin:5px 0;padding:6px 12px;border-left:3px solid #888;background:#f5f5f5}</style>'
            + ''.join(body))
    with open(os.path.join(session, '一页复盘.html'), 'w', encoding='utf-8') as f:
        f.write(page)


def worker(session):
    comments = load_comments(session)
    with open(os.path.join(session, 'transcript.json'), encoding='utf-8') as f:
        sentences = json.load(f)
    if not comments or not sentences:
        render(session, [], None, f'提问留言 {len(comments)} 条，转写 {len(sentences)} 句，不够生成复盘。')
        return print('内容太少，只写了说明页')
    embed = embedder()
    candidates = list(passages(sentences))
    vectors = embed([p['text'] for p in candidates])
    used = []  # one stretch of speech answers at most one question
    items = [(q, find_answer(q, candidates, vectors, used)) for q in top_questions(comments, embed)]
    answered = [(i, a) for i, (_, a) in enumerate(items, 1) if a]
    fix = None
    if answered:
        i, answer = max(answered, key=lambda x: x[1]['score'])
        fix = (i, *one_fix(answer))
    note = f'提问留言 {len(comments)} 条，转写 {len(sentences)} 句。问题归类和找回答由本机小模型完成，可能配错。'
    render(session, items, fix, note)
    print('已生成 一页复盘.html')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('session')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    session = os.path.realpath(args.session)
    if args.worker:
        return worker(session)
    sandbox.run(os.path.abspath(__file__), session, session, '--worker')


if __name__ == '__main__':
    main()

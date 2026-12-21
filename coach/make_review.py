"""Build the review page and the static on-screen prompt mock for one curated session.

Wording was chosen by an AI model from the de-identified text; verbatim quotes are cut from
transcript.json by time, never retyped. Static HTML only, nothing keeps running.

usage: make_review.py SESSION_DIR OUT_DIR
"""
import csv
import html
import json
import os
import re
import sys

import report

session, out = sys.argv[1], sys.argv[2]
with open(os.path.join(session, 'transcript.json'), encoding='utf-8') as f:
    speech = json.load(f)
with open(os.path.join(session, 'chat.csv'), encoding='utf-8-sig') as f:
    names = sorted({r['user_name'].strip() for r in csv.DictReader(f) if len(r['user_name'].strip()) >= 3} - {'不知道'},  # a nickname that is also an everyday phrase
                   key=len, reverse=True)


def scrub(text):
    for n in names:
        text = text.replace(n, '〔昵称〕')
    return re.sub(r'\d{7,}', '〔号码〕', text)


def quotes(ranges):
    blocks = []
    for start, end in ranges:
        part = [s for s in speech if start <= s['offset'] <= end]
        text = html.escape(scrub(''.join(s['text'] for s in part)))
        blocks.append(f'<blockquote><b>{report.clock(part[0]["offset"])}</b>{text}</blockquote>')
    return (f'<details><summary>看主播原话（{len(blocks)} 段）</summary>{"".join(blocks)}'
            '<p class="small">机器转写原样，有错字，以录音为准。</p></details>')


def link(label, url):
    return f'<a href="{url}">{label}</a>'


OUTLINE1 = link('数一大纲', 'https://kaoyan.eol.cn/kao_shi_da_gang/shuxue/202109/t20210916_2155978.shtml')
OUTLINE2 = link('数二大纲', 'https://kaoyan.eol.cn/kao_shi_da_gang/shuxue/202109/t20210916_2155979.shtml')
OUTLINE3 = link('数三大纲', 'https://kaoyan.eol.cn/kao_shi_da_gang/shuxue/202109/t20210916_2155980.shtml')
WHO = link('机构说明', 'https://m.koolearn.com/kaoyan/20260629/1955937.html')
LINE = link('新华网', 'https://www.news.cn/20260228/3222fe71a57348e7a59cb533e355c180/c.html')
FACTORS = link('新京报', 'https://www.bjnews.com.cn/detail/1772279531168618.html')
OUTLINE2B = link('新东方', 'https://kaoyan.xdf.cn/202409/13924739.html')
DATES = link('考试日期', 'https://www.stdaily.com/web/gdxw/2026-09/24/content_587301.html')

TAG = {'ok': ('ok', '有来源'), 'no': ('no', '未证实')}


def row(kind, text, source=''):
    cls, label = TAG[kind]
    return f'<li><span class="tag {cls}">{label}</span>{text}{"（" + source + "）" if source else ""}</li>'


def clock_list(points):
    return ''.join(f'<li>{text}<span class="at">{at}</span></li>' for text, at in points)


QUESTIONS = [
    {
        'id': 'q2', 'title': '数二今年难不难？', 'people': 30, 'messages': 32,
        'asks': ['数二难不难', '数二今年难不难', '不是数二到底难不难呀'],
        'points': [
            ('<b>大题偏难、计算量大、算不完</b>（他引团队数学老师和考生的反馈）', '00:38 · 02:40 · 03:22'),
            ('整体比去年高一些，难主要高在大题；老师没评价选填', '01:27 · 06:39'),
            ('分数估计：去年能做 130 的，今年约 120–125', '00:26'),
            ('平时 100–105 分的人最受影响，今年可能 90 分左右', '07:20 · 07:45'),
        ],
        'ranges': [(20, 44), (76, 101), (158, 164), (195, 203), (399, 409), (436, 484)],
        'answer': '今年数二偏难的反馈主要在大题：计算量大。先别急着给自己判分。',
        'reasons': [
            row('no', '大题偏难、计算量大：主播转述团队老师和考生的反馈'),
            row('ok', '数二满分 150、180 分钟，高等数学约占 80%，线性代数约占 20%', OUTLINE2 + '，2022 版'),
            row('ok', '2025 版数二：高数部分 118 分，线代部分 32 分', OUTLINE2B),
        ],
        'example': '考生反馈的是“算不完、写不完”。可以这样说：“卡在计算上、没写到最后，不等于你不会。”'
                   '（反馈来自主播转述，<span class="tag no">未证实</span>）',
        'limits': [
            row('ok', '只对考数二的人（主要是工学门类里的部分专硕）', WHO),
            row('ok', '难不难和能不能过线是两回事：国家线考后才公布，院校还可在其上另定要求', LINE),
            row('no', '现在是考后当天，没有真题、平均分和难度系数；任何估分都只是猜'),
        ],
        'todo': ['拿考生回忆版大题，请团队老师逐题标出“难在算”还是“难在想”',
                 '核对 2027 官方大纲的数二分值比例是否和 2022 版一致',
                 '成绩和国家线公布后回头验证“120–125”这类估计'],
        'form': ('短视频（60–90 秒）', '问的人最多、情绪正热，今天发最有用'),
        'angle': '难在算不完，不是你不行',
        'titles': ['数二大题算不完？先别急着给自己判分', '今年数二难在哪：考完当天能确定和不能确定的事'],
    },
    {
        'id': 'q1', 'title': '数一今年难不难？', 'people': 25, 'messages': 28,
        'asks': ['数一难不难', '数一比25难吗', '今年数一难度咋样'],
        'points': [
            ('<b>明确说比去年难</b>', '05:36'),
            ('难在想不起来、不知道怎么写（数二是算不完）', '03:17'),
            ('一位提前交卷的考生：估 130–140，一道选择拿不准，证明题“跟送分的一样”', '01:49 · 05:59'),
            ('平时能做 140 的，今年也应在 130 以上；和 2025 年比还是 2025 年难', '09:41 · 12:01'),
        ],
        'ranges': [(109, 135), (145, 153), (195, 200), (336, 345.5), (354, 388), (558, 582), (720, 725)],
        'answer': '目前听到的反馈是比去年难，难点在“想不到怎么下手”；但别拿高分考生的估分量自己。',
        'reasons': [
            row('no', '比去年难、难在思路：主播判断，加上他转述的考生反馈'),
            row('ok', '数一满分 150、180 分钟，高等数学约 60%，线性代数约 20%，概率统计约 20%', OUTLINE1 + '，2022 版'),
        ],
        'example': '那位提前交卷的考生估 130–140。要同时说清：这是一个高分段的个例，不代表多数人。'
                   '（<span class="tag no">未证实</span>）',
        'limits': [
            row('ok', '只对考数一的人（主要是理工类）', WHO),
            row('ok', '分数线受试题难度、阅卷情况等多种因素影响，现在推不出线', FACTORS),
            row('no', '“比 2025 年简单”“130 以上”都没有数据支撑'),
        ],
        'todo': ['收 3–5 位不同水平考生的反馈，别只靠一位高分学生',
                 '请团队老师找出“想不到怎么写”的是哪几题、考哪个知识点',
                 '阅卷后查是否有公开的平均分或难度数据'],
        'form': ('图文（一张长图）', '要逐题对照考点和卡点，读者会停下来看、会收藏'),
        'angle': '“想不起来”和“算不完”是两种难，应对办法不同',
        'titles': ['数一这次难在哪？不是算不动，是想不到', '考完数一脑子发空？先分清是哪一种难'],
    },
    {
        'id': 'q3', 'title': '数三什么难度？', 'people': 8, 'messages': 11,
        'asks': ['数三什么难度', '数三难不难', '今年数三难吗'],
        'points': [
            ('<b>选填不算难，和去年持平</b>', '03:35 · 08:41'),
            ('大题有两道偏、怪，大题难度上升', '03:39 · 08:46'),
            ('预测以后命题难度趋于平稳', '09:01'),
        ],
        'ranges': [(207, 228), (521, 534), (541, 553)],
        'answer': '目前反馈是选填和去年差不多，差距主要在两道比较偏的大题。',
        'reasons': [
            row('no', '选填持平、两道大题偏怪：主播转述团队老师的说法'),
            row('ok', '数三满分 150、180 分钟，微积分 60%，线性代数 20%，概率统计 20%', OUTLINE3 + '，2022 版'),
            row('no', '“以后难度趋于平稳”是预测，没有依据可查'),
        ],
        'example': '手上还没有那两道题的内容，先不举题。可以说：“拿到回忆版后，我把这两道单独讲。”',
        'limits': [
            row('ok', '只对考数三的人（主要是经济学、管理学门类）', WHO),
            row('no', '“偏、怪”因人而异；没见到题之前不要猜考了什么'),
        ],
        'todo': ['拿到那两道大题的回忆版，确认考点在不在大纲常见题型里',
                 '找两三位数三考生核对“选填和去年持平”'],
        'form': ('PPT（两三页）', '下次直播直接投屏讲这两道题；现在题目没到手，不急着单独发内容'),
        'angle': '丢分别怪整张卷子，看那两道题',
        'titles': ['数三选填和去年差不多，差距在两道大题', '数三那两道“怪题”到底怪在哪'],
    },
]

CSS = '''
:root{--ink:#1c2430;--mute:#667085;--line:#e4e7ec;--blue:#1d4ed8}
*{box-sizing:border-box}
body{margin:0 auto;max-width:820px;padding:28px 20px 60px;font:15px/1.7 -apple-system,"PingFang SC",sans-serif;color:var(--ink);background:#fff}
h1{font-size:25px;margin:0 0 4px}h2{font-size:21px;margin:44px 0 6px;padding-top:18px;border-top:3px solid var(--ink)}
h3{font-size:15px;margin:22px 0 6px;color:var(--blue)}
a{color:var(--blue)}ul,ol{margin:6px 0;padding-left:20px}li{margin:4px 0}
.small,.at{font-size:12.5px;color:var(--mute)}.at{margin-left:8px;white-space:nowrap}
.top{margin:18px 0 6px}
.bar{display:grid;grid-template-columns:150px 1fr 56px;gap:10px;align-items:center;margin:7px 0;text-decoration:none;color:var(--ink)}
.bar i{display:block;height:14px;background:var(--blue);border-radius:3px}.bar b{text-align:right}
.count{font-size:34px;font-weight:700;margin-right:4px}
.box{border:1px solid var(--line);border-left:4px solid var(--blue);border-radius:6px;padding:4px 14px 10px}
.lead{font-size:17px;font-weight:600;margin:6px 0}
.label{font-weight:600;margin:10px 0 0}
.tag{display:inline-block;font-size:11.5px;line-height:1.5;border-radius:4px;padding:0 5px;margin-right:6px;border:1px solid}
.tag.ok{color:#067647}.tag.no{color:#b42318}
summary{cursor:pointer;color:var(--blue)}
blockquote{margin:8px 0;padding:6px 12px;border-left:3px solid var(--line);color:#344054;font-size:13.5px}
blockquote b{display:block;color:var(--mute);font-weight:500}
table{border-collapse:collapse;width:100%}td{border-top:1px solid var(--line);padding:6px 8px 6px 0;vertical-align:top}td:first-child{width:80px;color:var(--mute)}
.tic{margin-top:44px;border:2px solid var(--ink);border-radius:8px;padding:6px 16px 12px}
'''


def question(n, q):
    asks = '、'.join(f'“{a}”' for a in q['asks'])
    return f'''
<h2 id="{q['id']}">第 {n} 格　{q['title']}</h2>
<h3>① 多少人问</h3>
<p><span class="count">{q['people']}</span>人问，共 {q['messages']} 条。例如 {asks}</p>
<h3>② 主播当时怎么答</h3>
<ul>{clock_list(q['points'])}</ul>
{quotes(q['ranges'])}
<h3>③ 建议的结构化回答（只是参考，请用自己的话再说一遍）</h3>
<div class="box">
<p class="label">结论</p><p class="lead">{q['answer']} <span class="tag no">难度判断未证实</span></p>
<p class="label">理由和出处</p><ul>{''.join(q['reasons'])}</ul>
<p class="label">例子</p><p>{q['example']}</p>
<p class="label">适用边界</p><ul>{''.join(q['limits'])}</ul>
</div>
<h3>④ 播后行动</h3>
<table>
<tr><td>还要查</td><td><ol>{''.join(f'<li>{t}</li>' for t in q['todo'])}</ol></td></tr>
<tr><td>做成</td><td><b>{q['form'][0]}</b>：{q['form'][1]}</td></tr>
<tr><td>切入角度</td><td>{q['angle']}</td></tr>
<tr><td>标题备选</td><td>{''.join(f'<div>《{t}》</div>' for t in q['titles'])}</td></tr>
</table>'''


top = ''.join(
    f'<a class="bar" href="#{q["id"]}"><span>{q["title"]}</span>'
    f'<span><i style="width:{q["people"] * 100 // 30}%"></i></span><b>{q["people"]} 人</b></a>'
    for q in QUESTIONS)

tic_quote = ''.join(s['text'] for s in speech if 24 <= s['offset'] <= 44)
tic_total = ''.join(s['text'] for s in speech).count('同学')


def page(title, css, body):
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>'
            f'<style>{css}</style></head><body>{body}</body></html>')


review = f'''<h1>直播复盘：考研数学刚考完，大家最想问什么</h1>
<p class="small">大森老师讲考研 · 公开直播 · 北京时间 12 月 20 日 11:45 起 15 分钟 · {DATES}为 12 月 19–20 日<br>
提问留言 134 条，来自 118 人。归类、要点和建议由 AI 模型根据去掉昵称和 ID 的文字整理。</p>
<div class="top">{top}</div>
<p>三科一句话：主播认为<b>都比去年难，但没有 2025 年难</b>。<span class="tag no">未证实</span>
　<a href="提示屏.html">看直播时提示屏示意 →</a></p>
<p class="small">标记：<span class="tag ok">有来源</span>点链接可核对
<span class="tag no">未证实</span>只有本场直播的说法，或查不到出处。主播本人没进考场。分值比例查到的是旧版大纲页，以 2027 官方大纲为准。</p>
{''.join(question(n, q) for n, q in enumerate(QUESTIONS, 1))}
<p class="small" style="margin-top:32px">问了但没接住：396（5 人问）、英语二（2 人问），这 15 分钟的转写里没找到回答。</p>
<div class="tic">
<h3>下次开播只改这一条：别拿“同学们”垫话</h3>
<p>回答数二的开头 20 秒里“同学”出现 {tic_quote.count('同学')} 次，整场 15 分钟 {tic_total} 次，结论被切得很碎。</p>
<p><b>做法：</b>称呼只在换话题时叫一次；想词的时候停半秒，不用任何词去填。</p>
</div>'''

PROMPTS = [
    ('数二难不难', 30, [('大题偏难，算得多', '说明是考场反馈，还没核实'),
                      ('难 ≠ 过不了线', '线考后才公布，现在别估'),
                      ('先把下一科考好', '不对答案，不给自己判分')]),
    ('数一难不难', 25, [('比去年难，难在想不到', '说明是考场反馈，还没核实'),
                      ('高分个例不代表大家', '别拿 130–140 量自己'),
                      ('分清两种难', '想不起来，还是算不完')]),
    ('数三什么难度', 8, [('选填和去年差不多', '说明是考场反馈，还没核实'),
                      ('差距在两道大题', '偏、怪，因人而异'),
                      ('没见题不猜题', '拿到回忆版再讲')]),
]

PROMPT_CSS = '''
body{margin:0;background:#0f141c;color:#f2f4f7;font:16px/1.5 -apple-system,"PingFang SC",sans-serif;padding:24px}
p{color:#98a2b3;margin:0 0 18px}a{color:#84adff}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;align-items:start}
details{background:#1b2330;border-radius:12px;border:2px solid #2b3648}
details[open]{border-color:#84adff}
summary{list-style:none;cursor:pointer;padding:18px}summary::-webkit-details-marker{display:none}
summary b{display:block;font-size:24px;line-height:1.35}
summary span{color:#98a2b3}summary em{font-style:normal;font-size:30px;color:#fdb022;font-weight:700;margin-right:4px}
ol{margin:0;padding:0 18px 14px 40px}li{margin:12px 0}li b{display:block;font-size:20px}li span{color:#98a2b3;font-size:14px}
@media(max-width:700px){.grid{grid-template-columns:1fr}}
'''

cells = ''.join(
    f'<details><summary><b>{title}</b><span><em>{people}</em>人问 · 点开看提词</span></summary><ol>'
    + ''.join(f'<li><b>{a}</b><span>{b}</span></li>' for a, b in cues) + '</ol></details>'
    for title, people, cues in PROMPTS)
prompt = (f'<p>直播时提示屏（示意页，内容固定，不会自动更新）　<a href="复盘.html">← 回复盘页</a></p>'
          f'<div class="grid">{cells}</div>')

os.makedirs(out, exist_ok=True)
for name, body in (('复盘.html', page('直播复盘', CSS, review)), ('提示屏.html', page('直播时提示屏', PROMPT_CSS, prompt))):
    with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
        f.write(body)
    text = re.sub(r'(?s)<style>.*?</style>|<[^>]+>', ' ', body)
    print(os.path.join(out, name), 'names in visible text:', sum(n in text for n in names))

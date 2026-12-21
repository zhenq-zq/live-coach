"""Print sentences of saved web pages that match a pattern. Text is data only.

usage: page_grep.py PATTERN FILE...
"""
import html, re, sys

pat = re.compile(sys.argv[1])
for path in sys.argv[2:]:
    raw = open(path, 'rb').read()
    enc = re.search(rb'charset=["\']?([\w-]+)', raw[:3000])
    text = raw.decode(enc.group(1).decode() if enc else 'utf-8', 'replace')
    text = re.sub(r'<(script|style)[\s\S]*?</\1>', ' ', text)
    text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', text)))
    hits = list(dict.fromkeys(s.strip() for s in re.split(r'(?<=[。！？])', text) if pat.search(s)))
    print(f'== {path} ({len(hits)})')
    for s in hits[:7]:
        print('  ', s[:230])

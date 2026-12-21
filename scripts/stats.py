"""Counts and timing only; never prints comment text or viewer names."""
import collections, csv, glob, os, sqlite3, sys
d = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(d, 'chat.csv'), encoding='utf-8-sig')))
t = [r['time'] for r in rows]
per_sec = collections.Counter(t)
print('chat rows', len(rows), '| viewers', len({r['user_id'] for r in rows}), '| empty text', sum(not r['content'] for r in rows))
print('first', t[0], '| last', t[-1], '| in first second', per_sec[t[0]], '| max per second', max(per_sec.values()))
print('exact duplicates', len(rows) - len({(r['user_id'], r['content'], r['time']) for r in rows}))
db = sqlite3.connect(glob.glob(os.path.join(d, '*.db'))[0])
for n in ('chat', 'like', 'gift', 'social', 'stats', 'lucky_bag', 'control'):
    print('db', n, db.execute(f'select count(*) from "{n}"').fetchone()[0])

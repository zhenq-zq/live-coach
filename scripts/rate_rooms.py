"""Sample one room's comments for N seconds and print counts only (no text, no names).

usage: rate_rooms.py ROOM SECONDS
"""
import csv, glob, json, os, re, shutil, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'coach'))
import record  # sets the sandboxed signer PATH and the vendor import path

room, seconds = sys.argv[1], int(sys.argv[2])
out = os.path.join(ROOT, 'data', 'probe', room)
os.makedirs(out, exist_ok=True)
os.chdir(out)
with open('config.yaml', 'w') as f:
    f.write(f'output_dir: {json.dumps(out)}\nbarrage: {{csv: true, sqlite: false}}\nrecord: {{enabled: false}}\n')
record.fetcher.INTERACTIVE_TYPES |= {'WebcastRoomUserSeqMessage'}
bot = record.Collector(room, config_file=os.path.join(out, 'config.yaml'), log_level='NONE')
threading.Thread(target=bot.start, daemon=True).start()
time.sleep(seconds)
bot.stop()
rows = [r for p in glob.glob(os.path.join(out, '*', '*', 'chat.csv')) for r in csv.DictReader(open(p, encoding='utf-8-sig'))]
q = [r for r in rows if re.search(r'[?？]|吗|么|怎|如何|能不能|多少|哪|难不难', r['content']) and len(r['content']) >= 5]
print('RESULT', room, bot.anchor_name, '| comments', len(rows), '| questions', len(q), '| askers', len({r['user_id'] for r in q}), flush=True)
os._exit(0)

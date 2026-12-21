"""Static audit of an obfuscated webmssdk sign.js. Parses text only, never executes it."""
import ast, re, sys

STR = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')

def literals(src):
    out = []
    for m in STR.finditer(src):
        try:
            out.append(ast.literal_eval(m.group(0)))
        except Exception:
            out.append(m.group(0)[1:-1])
    return out

def string_table(src):
    """Return w_0x42f5()'s array, rotated the same way the script rotates it."""
    start = src.index('[', src.index('function w_0x42f5'))
    arr = []
    pos = start + 1
    while True:
        while src[pos] in ' \t\r\n,':
            pos += 1
        if src[pos] == ']':
            break
        m = STR.match(src, pos)
        arr.append(ast.literal_eval(m.group(0)))
        pos = m.end()
    head = src[:src.index('function w_0x42f5')]
    expr = re.search(r'var n = (.*?);\s*if \(n === r\)', head, re.S).group(1)
    target = int(re.search(r'\(w_0x42f5,\s*(\d+)\)', src).group(1))
    idx = [int(x) for x in re.findall(r't\((\d+)\)', expr)]

    def js_int(s):
        m = re.match(r'\s*[+-]?\d+', s)
        return int(m.group(0)) if m else float('nan')

    py = re.sub(r'parseInt\(t\((\d+)\)\)', r'v[\1]', expr)
    for _ in range(len(arr)):
        v = {i: js_int(arr[i - 350]) for i in idx}
        if eval(py, {'__builtins__': {}}, {'v': v}) == target:  # arithmetic only
            return arr
        arr.append(arr.pop(0))
    raise SystemExit('rotation not found')

if __name__ == '__main__':
    vendor, upstream = (open(p, encoding='utf-8').read() for p in sys.argv[1:3])
    a, b = literals(vendor), literals(upstream)
    sa, sb = {s for s in a if len(s) > 2}, {s for s in b if len(s) > 2}
    print('long blobs (vendor/upstream/shared):', sum(len(s) > 200 for s in sa), sum(len(s) > 200 for s in sb), sum(len(s) > 200 for s in sa & sb))
    print('literals only in vendor:', [s[:80] for s in sa - sb][:40])
    table = string_table(vendor)
    print('table size', len(table))
    for i in sorted({int(x) for x in re.findall(r'(?:_0x13db80|_0x20dc8b)\((\d+)\)', vendor)}):
        print('decoded', i, repr(table[i - 350]))
    bad = re.compile(r'(?i)child_process|exec|spawn|^fs$|^net$|^https?$|^dns$|readfile|writefile|homedir|process|require|\.ssh|cookie|password|token|://|\.com|\.cn')
    print('flagged table entries:', sorted({s for s in table if len(s) < 200 and bad.search(s)}))

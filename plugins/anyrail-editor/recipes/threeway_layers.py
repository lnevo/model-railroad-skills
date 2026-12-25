"""Python 3.10+. Pass the original threeway_3.any as the only argument."""
from pathlib import Path
import sys, struct, hashlib
src = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(src).hexdigest() != '06669ceb2cca95f360bd0f53644534cda42b391c9095d126e14bdc9ed1f5aea7':
    raise ValueError('Expected the original threeway_3.any')

def put(buf, k, n):
    struct.pack_into('<I', buf, k, n)

def layer(n, name, count):
    text = name.encode('ascii')
    return struct.pack('<HIQ', 41, n, len(text)) + text + struct.pack('<BBHIQI', 1, 0, 43, n + 1, count, 1)

def flex(j, n):
    t = bytearray(src[4375 + j * 789:5164 + j * 789])
    for k in [2, 109, 282, 286, 338, 342, 402, 424, 446, 468, 547, 553, 579, 585, 591, 597, 603, 617, 623]:
        old = struct.unpack_from('<I', t, k)[0]
        assert 60 + 13 * j <= old < 73 + 13 * j
        put(t, k, old + n - 60 - 13 * j)
    return t

def build(groups):
    head = bytearray(src[:4333])
    put(head, 1131, 2 + len(groups))
    put(head, 1244, 3)
    head.extend(flex(0, 58))
    n = 71
    refs = [58]
    for name, items in groups:
        last = n
        head.extend(layer(n, name, len(items)))
        n += 2
        for j in items:
            refs.append(n)
            head.extend(flex(j, n))
            n += 13
    tail = bytearray(src[6742:])
    put(tail, 2, last)
    for off, j in [(6810, 1), (6841, 0), (6903, 2)]:
        put(tail, off - 6742, refs[j])
        put(tail, off + 6 - 6742, refs[j] + 2)
    for j, off in enumerate([6804, 6835, 6866, 6897, 6955, 7042]):
        put(tail, off - 6742, n + j)
    return head + tail
groups = [('Cement', []), ('Carbon', []), ('Chemical', []), ('Transload', [1]), ('Coke', [2])]
for name, g in [('Threeway_Center.any', [('Industry', [1, 2])]), ('Threeway_Industries.any', [(f'Industry {i + 1} - {label}', items) for i, (label, items) in enumerate(groups)])]:
    with open(name, 'xb') as f:
        f.write(build(g))

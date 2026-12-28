"""Python 3.10+, supply original add_1.any and add_2.any in that order."""
from pathlib import Path
import struct, uuid, sys, hashlib
s, r = [Path(f).read_bytes() for f in sys.argv[1:]]
if [hashlib.sha256(d).hexdigest() for d in (s, r)] != ['ec76c2e2b27883e170919027fa6d7f6871fd22fef3c9cd8c6e0358e2bc5c6212', '7103663582c69642ab3025adfcfea4aa419325a0ec902c33d240e35e8f685581']:
    raise ValueError('Requires original pair')

def put(d, i, j):
    struct.pack_into('<I', d, i, j)

def inc(d, offsets, delta):
    for i in offsets:
        put(d, i, struct.unpack_from('<I', d, i)[0] + delta)

def xy(d, i):
    return complex(*struct.unpack_from('<dd', d, i))

def move(d, i, z):
    struct.pack_into('<dd', d, i, z.real, z.imag)

def uid():
    return str(uuid.uuid4()).encode()
t = bytearray(r[3635:3661] + s[1271:1303] + s[1308:1320] + s[1325:1329] + s[1608:1775] + s[1531:1597] + s[1602:1843] + s[1848:1860] + s[1865:2096] + s[2101:2113] + s[2118:2122] + s[2127:2129] + s[2134:2142] + s[2147:2149] + s[2154:2158] + s[2163:2337] + s[2347:2355] + s[2360:2362] + s[2367:2389] + s[2394:2396] + s[2401:2405] + s[2410:2418] + s[2423:2425] + s[2451:2455] + s[2460:2612] + s[2617:2629] + s[2634:2678] + s[2683:2691] + uid() + s[3560:3635])
assert len(t) == 1376, len(t)
ids = [70, 241, 261, 309, 480, 500, 560, 731, 819, 823, 875, 879, 931, 935, 1007, 1031, 1045, 1074, 1103, 1134, 1158, 1172]
assert [struct.unpack_from('<I', t, i)[0] for i in ids] == list(range(8, 30))
inc(t, ids + [1013, 1019, 1025, 1051, 1080, 1109, 1140, 1146, 1152, 1178, 1215, 1221, 1231, 1237], 36)
shift = xy(s, 2223) - xy(s, 2167)
for i in (245, 265, 484, 504, 735, 827, 883, 939):
    move(t, i, xy(t, i) + shift)

def flex(j):
    d = bytearray(r[3635 + 788 * j:4423 + 788 * j])
    inc(d, [2, 108, 281, 285, 337, 341, 401, 423, 445, 467, 546, 552, 578, 584, 590, 596, 602, 616, 622], 23)
    put(d, 6, 5 + j)
    d[677:713] = uid()
    u = xy(d, 289)
    v = xy(d, 345) - u
    for i, k in [(289, 0), (345, 1), (405, 0), (427, 0.25), (449, 0.75), (471, 1)]:
        move(d, i, u + shift + v * k * (18 * 2.54 / abs(v)))
    struct.pack_into('<d', d, 523, 18 * 2.54)
    return d

def save(name, extra):
    head = bytearray(s[:3635])
    tail = bytearray(s[3635:])
    n = 66 + 13 * len(extra)
    links = [(43, 52, 7, 18)]
    if extra:
        links.extend([(66, 68, 43, 54), (79, 81, 43, 56)])
    put(head, 1205, 3 + len(extra))
    for i, v in [(3673, len(links) + 1), (3697, n), (3755, n + 1 + len(links)), (3842, n + 2 + len(links)), (3858, 5 + len(extra))]:
        put(tail, i - 3635, v)
    conn = b''.join((struct.pack('<HIHIHIHIHIB', 94, n + 1 + i, 46, p, 57, e, 46, q, 57, f, 0) for i, (p, e, q, f) in enumerate(links)))
    with open(name, 'xb') as out:
        out.write(head + t + b''.join(extra) + tail[:91] + conn + tail[91:])
save('Twin_6R.any', [])
save('Twin_6R_Flex.any', [flex(0), flex(1)])

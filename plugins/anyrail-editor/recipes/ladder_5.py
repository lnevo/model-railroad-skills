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
import math, cmath
head = bytearray(s[:3635])
tail = bytearray(s[3635:])
for i in [1535, 1555, 1779, 1799, 2040, 2167, 2223, 2279, 3131, 3187, 3252, 3274, 3296, 3318]:
    move(head, i, xy(head, i) - 32)
ang = math.radians(9.5)
unit = cmath.exp(1j * ang)
pitch = 2.25 * 2.54 / math.sin(ang)
parts = []
links = []
n = 43
toes = [xy(head, 2167) + i * pitch for i in range(4)]

def addflex(start, end, prev, port, arc=False):
    global n
    d = bytearray(r[3635:4423])
    inc(d, [2, 108, 281, 285, 337, 341, 401, 423, 445, 467, 546, 552, 578, 584, 590, 596, 602, 616, 622], n - 43)
    put(d, 6, 4 + len(parts))
    d[677:713] = uid()
    v = end - start
    h = v / 4
    h1 = h2 = h
    if arc:
        h1 = 4 * radius * math.tan(ang / 4) / 3
        h2 = h1 * unit
        struct.pack_into('<ddd', d, 507, ang, radius, -1.0)
    else:
        assert abs(v) <= 91.45
        struct.pack_into('<d', d, 523, abs(v))
    for off, z in [(289, start), (345, end), (405, start), (427, start + h1), (449, end - h2), (471, end)]:
        move(d, off, z)
    for off, vec in [(313, h1), (369, -h2)]:
        struct.pack_into('<d', d, off, (math.pi / 2 - cmath.phase(vec)) % math.tau)
    links.append((n, n + 2, prev, port))
    parts.append(d)
    n += 13
    return (n - 13, n - 9)
switches = [(7, 18, 20)]
for j in range(1, 4):
    prev, port, _ = switches[-1]
    lead, pin = addflex(toes[j - 1] + shift, toes[j], prev, port)
    d = bytearray(t)
    inc(d, [2] + ids + [1013, 1019, 1025, 1051, 1080, 1109, 1140, 1146, 1152, 1178, 1215, 1221, 1231, 1237], n - 43)
    put(d, 6, 4 + len(parts))
    d[1265:1301] = uid()
    for i in (245, 265, 484, 504, 735, 827, 883, 939):
        move(d, i, xy(t, i) - xy(t, 827) + toes[j])
    links.append((n, n + 9, lead, pin))
    switches.append((n, n + 11, n + 13))
    parts.append(d)
    n += 23

def yard(z, prev, port):
    v = (291 - z.real) / unit.real * unit
    m = math.ceil(abs(v) / 91.45)
    for j in range(m):
        prev, port = addflex(z + j * v / m, z + (j + 1) * v / m, prev, port)
for toe, (prev, _, port) in zip(toes, switches):
    yard(toe + xy(s, 2279) - xy(s, 2167), prev, port)
z = toes[-1] + shift
radius = (2.25 * 2.54 - 2.5521 * unit.real) / (1 - unit.real)
end = z + radius * (unit - 1) / 1j
yard(end, *addflex(z, end, *switches[-1][:2], arc=True))
put(head, 1205, 2 + len(parts))
for i, v in [(3673, len(links) + 1), (3697, n), (3755, n + 1 + len(links)), (3842, n + 2 + len(links)), (3858, 4 + len(parts))]:
    put(tail, i - 3635, v)
conn = b''.join((struct.pack('<HIHIHIHIHIB', 94, n + 1 + i, 46, p, 57, e, 46, q, 57, f, 0) for i, (p, e, q, f) in enumerate(links)))
with open('Five_Track_Test.any', 'xb') as out:
    out.write(head + b''.join(parts) + tail[:91] + conn + tail[91:])

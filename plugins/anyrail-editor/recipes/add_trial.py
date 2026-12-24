"""Specific to supplied add_1.any and add_2.any. Python 3.10+. Run in a fresh output folder with the two source paths as arguments."""
from pathlib import Path
import sys, struct, hashlib, uuid
src, ref = [Path(f).read_bytes() for f in sys.argv[1:]]
if [hashlib.sha256(d).hexdigest() for d in (src, ref)] != ['ec76c2e2b27883e170919027fa6d7f6871fd22fef3c9cd8c6e0358e2bc5c6212', '7103663582c69642ab3025adfcfea4aa419325a0ec902c33d240e35e8f685581']:
    raise ValueError('Wrong fixture pair')

def put(d, i, j):
    struct.pack_into('<I', d, i, j)

def link(n, p, e, q, f):
    return struct.pack('<HIHIHIHIHIB', 94, n, 46, p, 57, e, 46, q, 57, f, 0)

def assemble(parts, connections, nextid):
    head = bytearray(src[:3635])
    tail = bytearray(src[3635:])
    n = len(parts)
    j = len(connections)
    put(head, 1205, 2 + n)
    put(tail, 3673 - 3635, 1 + j)
    put(tail, 3697 - 3635, 43 + 13 * n)
    put(tail, 3755 - 3635, 44 + 13 * n + j)
    put(tail, 3842 - 3635, 45 + 13 * n + j)
    put(tail, 3858 - 3635, nextid)
    return head + b''.join(parts) + tail[:91] + b''.join((link(44 + 13 * n + i, *args) for i, args in enumerate(connections))) + tail[91:]
straight = ref[3635:4423]
branch = ref[4423:5211]
both = [(56, 58, 7, 20), (43, 45, 7, 18)]
assert assemble([straight, branch], both, 6) == ref
one = assemble([straight], [(43, 45, 7, 18)], 5)
extra = bytearray(straight)
for off in (2, 108, 281, 285, 337, 341, 401, 423, 445, 467, 546, 552, 578, 584, 590, 596, 602, 616, 622):
    put(extra, off, struct.unpack_from('<I', straight, off)[0] + 26)
put(extra, 6, 6)
extra[677:713] = str(uuid.uuid4()).encode()
x, y = struct.unpack_from('<dd', src, 3131)
for pos, f in [(289, 1), (345, 0), (405, 1), (427, 0.75), (449, 0.25), (471, 0)]:
    struct.pack_into('<dd', extra, pos, x - 25.4 * f, y)
struct.pack_into('<d', extra, 523, 25.4)
full = assemble([straight, branch, extra], both + [(69, 73, 30, 32)], 7)
for name, d in [('Add_Through.any', one), ('Add_Extension_10in.any', full)]:
    with open(name, 'xb') as f:
        f.write(d)

"""Experimental native layer tools for the observed AnyRail archive variant."""
import argparse
import json
from pathlib import Path
import re
import struct

HEADER = (struct.pack("<Q", 22) + b"serialization::archive"
          + bytes.fromhex("11 00 04 04 04 08 01 00 00 00") + struct.pack("<Q", 7) + b"AnyRail")
FIRST = bytes.fromhex("29 00 01 03 00 00 00")
LATER = re.compile(rb"\x29\x00....[\x01-\xff]\x00{7}", re.S)


class PlanError(Exception):
    """Unsupported archive or unsafe edit."""


def layers(data):
    """Return (name, length-field offset, end of name) for every recognized layer."""
    start = data.find(FIRST)
    if not data.startswith(HEADER) or start < 22 or data.count(FIRST) != 1 or b"CWorkArea" not in data[start:]:
        raise PlanError("Unsupported or incomplete AnyRail archive")
    count = int.from_bytes(data[start-22:start-14], "little")
    records = []
    for i in [start] + [m.start() for m in LATER.finditer(data, start+7)]:
        first = i == start
        off = i + (11 if first else 6)
        size = int.from_bytes(data[off:off+8], "little")
        end = off + 8 + size
        marker = bytes.fromhex("2b 00 01 04 00 00 00") if first else b"+\x00"
        at = end + (7 if first else 2)
        if not data.startswith(marker, at):
            continue
        ident = int.from_bytes(data[off-4:off], "little")
        next_id = at + len(marker)
        if int.from_bytes(data[next_id:next_id+4], "little") != ident + 1:
            raise PlanError("Unexpected layer object ID")
        name = data[off+8:end].decode("ascii")
        if not name or not name.isprintable() or size > 255:
            raise PlanError("Unsupported layer name")
        records.append((name, off, end))
    if len(records) != count or not records or records[0][1] != start + 11:
        raise PlanError(f"Expected {count} layers, recognized {len(records)}")
    return records


# Observed layer pointer followed by the section table header. Only search
# after the final layer and before the work area, never in the whole archive.
_ACTIVE = re.compile(rb"\x29\x00(.{4})\x00\x03\x00{8}.{8}\x01\x00{4}", re.S)


def _active_reference(data):
    rows = layers(data)
    start = rows[-1][2] + 2
    stop = data.find(b"CWorkArea", start)
    refs = list(_ACTIVE.finditer(data, start, stop))
    if stop < 0 or len(refs) != 1:
        raise PlanError("Missing or ambiguous active layer reference")
    ids = {bytes(data[off-4:off]): name for name, off, _ in rows}
    if len(ids) != len(rows):
        raise PlanError("Duplicate layer object ID")
    return refs[0].start(1), refs[0].group(1), ids


def active_layer(data):
    """Resolve the saved insertion target, independently of visibility."""
    _, key, ids = _active_reference(data)
    if key not in ids:
        raise PlanError(f"Invalid active layer ID {int.from_bytes(key, 'little')}")
    return ids[key]


def repair_active(data, name):
    """Retarget a dangling reference to an explicitly chosen visible layer."""
    offset, key, ids = _active_reference(data)
    if key in ids:
        raise PlanError("Active layer already resolves")
    if not visibility(data).get(name):
        raise PlanError("Choose an existing visible layer by exact name")
    target = next(k for k, value in ids.items() if value == name)
    updated = data[:offset] + target + data[offset+4:]
    if active_layer(updated) != name:
        raise PlanError("Active layer verification failed")
    return updated


def rename(data, old, new):
    active_layer(data)
    rows = layers(data)
    names = [name for name, _, _ in rows]
    if names.count(old) != 1:
        raise PlanError(f"Expected exactly one layer named {old!r}")
    if not new.strip() or not new.isascii() or not new.isprintable() or len(new) > 255:
        raise PlanError("Use 1 to 255 printable ASCII characters")
    index = names.index(old)
    if new == old or new.casefold() in {n.casefold() for i, n in enumerate(names) if i != index}:
        raise PlanError(f"Layer already exists: {new!r}")
    _, off, end = rows[index]
    updated = data[:off] + struct.pack("<Q", len(new)) + new.encode("ascii") + data[end:]
    names[index] = new
    if [n for n, _, _ in layers(updated)] != names:
        raise PlanError("Layer verification failed")
    return updated


def visibility(data):
    rows = layers(data)
    if any(data[h] not in (0, 1) for _, _, h in rows):
        raise PlanError("Unexpected visibility flag")
    if len({name.casefold() for name, _, _ in rows}) != len(rows):
        raise PlanError("Ambiguous layer names")
    return {name: bool(data[h]) for name, _, h in rows}


def view(data, names):
    """Apply a complete visible-layer list, preserving every other byte."""
    active_layer(data)
    current = visibility(data)
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise PlanError("Expected a nonempty JSON list of layer names")
    keep = set(names)
    if len(keep) != len(names) or keep - current.keys():
        raise PlanError(f"Duplicate or unknown layers: {sorted(keep - current.keys())}")
    out = bytearray(data)
    for name, _, h in layers(data):
        out[h] = int(name in keep)
    if visibility(out) != {name: name in keep for name in current}:
        raise PlanError("Visibility verification failed")
    return bytes(out)


def saved_names(raw):
    """Decode a saved layer list: UTF-8 with or without a BOM, or UTF-16 with one."""
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(bom):
            return json.loads(raw.decode(codec))
    return json.loads(raw.decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("layers", "rename"):
        cmd = sub.add_parser(action)
        cmd.add_argument("source", type=Path)
    cmd.add_argument("old")
    cmd.add_argument("new")
    cmd.add_argument("output", type=Path)
    snapshot = sub.add_parser("visible")
    snapshot.add_argument("source", type=Path)
    preset = sub.add_parser("view")
    preset.add_argument("source", type=Path)
    preset.add_argument("preset", type=Path)
    preset.add_argument("output", type=Path)
    check = sub.add_parser("active")
    check.add_argument("source", type=Path)
    repair = sub.add_parser("repair-active")
    repair.add_argument("source", type=Path)
    repair.add_argument("layer")
    repair.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        data = args.source.read_bytes()
        if args.action == "active":
            print(active_layer(data))
            return
        if args.action == "repair-active":
            data = repair_active(data, args.layer)
        if args.action == "visible":
            print(json.dumps([n for n, on in visibility(data).items() if on], indent=2))
            return
        if args.action == "view":
            data = view(data, saved_names(args.preset.read_bytes()))
        if args.action == "rename":
            data = rename(data, args.old, args.new)
        if args.action in ("view", "rename", "repair-active"):
            with args.output.open("xb") as out:
                out.write(data)
        for name, _, h in layers(data):
            if args.action != "view" or data[h]:
                print(name)
    except (json.JSONDecodeError, OSError, PlanError, UnicodeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

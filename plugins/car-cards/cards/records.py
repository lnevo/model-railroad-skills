"""Read a list of plain records, a JSON or CSV file, and check it before anything is drawn.

JSON: a list of objects whose values are text. CSV: a header line, then one record a line.
Every error names the row and the column: a CSV row by its number in a spreadsheet, a JSON one by
its place in the list.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

# Characters a Word file cannot hold, and line breaks and tabs, which would spoil a card's layout.
UNPRINTABLE = re.compile("[\\x00-\\x1f\\x7f\\ud800-\\udfff\\ufffe\\uffff]")


@dataclass(frozen=True)
class Columns:
    what: str                       # one record, for the messages: "shipment"
    key: str                        # the column that names a record in the messages
    required: tuple[str, ...]
    optional: tuple[str, ...]
    lists: tuple[str, ...] = ()     # columns that hold a list of lines

    @property
    def known(self) -> tuple[str, ...]:
        return self.required + self.optional


def _text(value, where: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise SystemExit(f"{where} must be text, not {value!r}")
    found = UNPRINTABLE.search(value)
    if found:
        raise SystemExit(f"{where} holds a line break or another character that cannot print ({found.group()!r})")
    return value


def check(rows, columns: Columns, labels: list[str] | None = None) -> list[dict]:
    """The records with every column present and the spaces round each value removed; a missing or
    null value is ''. A list column becomes a tuple of lines. Stops at the first mistake."""
    if not isinstance(rows, (list, tuple)):
        raise SystemExit(f"Expected a list of {columns.what}s, found {type(rows).__name__}")
    out = []
    for i, row in enumerate(rows):
        where = label(i, row, columns, labels)
        if not isinstance(row, dict):
            raise SystemExit(f"{where}: expected an object with named columns, found {type(row).__name__}")
        unknown = [str(c) for c in row if c not in columns.known]
        if unknown:
            raise SystemExit(f"{where}: unknown column {', '.join(unknown)}; known: {', '.join(columns.known)}")
        done: dict = {}
        for column in columns.known:
            value = row.get(column)
            if column in columns.lists:
                if value is not None and not isinstance(value, (list, tuple)):
                    raise SystemExit(f"{where}: {column} must be a list of lines")
                done[column] = tuple(_text(v, f"{where}: {column} line {n}").rstrip()
                                     for n, v in enumerate(value or (), 1))
            else:
                done[column] = _text(value, f"{where}: {column}").strip()
            if column in columns.required and not done[column]:
                raise SystemExit(f"{where}: {column} is missing or blank")
        out.append(done)
    return out


def label(i: int, row, columns: Columns, labels: list[str] | None = None) -> str:
    """What the messages call record i: its place, and its key when it has one."""
    where = labels[i] if labels else f"{columns.what} {i + 1}"
    name = row.get(columns.key) if isinstance(row, dict) else None
    return f"{where} ({name.strip()})" if isinstance(name, str) and name.strip() else where


def read(path: Path, columns: Columns) -> tuple[list, list[str]]:
    """The file's records, not yet checked, and a label for each that names the file and the row."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in (".json", ".csv"):
        raise SystemExit(f"{path}: expected a .json or .csv file")
    try:
        content = path.read_bytes().decode("utf-8-sig")
    except OSError as err:
        raise SystemExit(f"Cannot read {path}: {err.strerror or err}") from None
    except UnicodeDecodeError:
        raise SystemExit(f"{path} is not UTF-8 text. Save it again as UTF-8.") from None
    if kind == ".csv":
        return _read_csv(path, content, columns)
    try:
        rows = json.loads(content)
    except ValueError as err:
        raise SystemExit(f"{path} is not valid JSON: {err}") from None
    if not isinstance(rows, list):
        raise SystemExit(f"{path}: expected a list of {columns.what}s, found {type(rows).__name__}")
    return rows, [f"{path}: {columns.what} {i}" for i in range(1, len(rows) + 1)]


def _read_csv(path: Path, content: str, columns: Columns) -> tuple[list[dict], list[str]]:
    try:
        lines = list(csv.reader(io.StringIO(content, newline=""), strict=True))
    except csv.Error as err:
        raise SystemExit(f"{path} is not valid CSV: {err}") from None
    if not lines:
        raise SystemExit(f"{path} is empty: expected a header line with the column names")
    header = [h.strip() for h in lines[0]]
    missing = [c for c in columns.required if c not in header]
    unknown = [h or "(blank)" for h in header if h not in columns.known]
    twice = sorted({h for h in header if header.count(h) > 1})
    for problem, names in (("no column", missing), ("unknown column", unknown), ("more than one column", twice)):
        if names:
            raise SystemExit(f"{path}: {problem} {', '.join(names)}; known: {', '.join(columns.known)}")
    rows, labels = [], []
    for number, cells in enumerate(lines[1:], 2):
        if not any(c.strip() for c in cells):
            continue
        where = f"{path}: row {number}"
        if len(cells) != len(header):
            raise SystemExit(f"{where} has {len(cells)} values for {len(header)} columns")
        row: dict = dict(zip(header, cells))
        for column in columns.lists:
            if column in row:
                row[column] = [part.strip() for part in row[column].split("|")] if row[column].strip() else []
        rows.append(row)
        labels.append(where)
    return rows, labels

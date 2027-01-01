"""Waybill labels: an empty bill and a freight bill for each shipment, one to a card slot.

The empty bill sends an empty car to the loading station; the freight bill sends the load on to the
unloading station. Shipments are plain records (COLUMNS), from a file or from another program.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from . import layout, records
from .config import Config
from .layout import DIVIDER_CLR, INNER_BORDER, LABEL_CLR, VALUE_CLR, CardSize, SheetSpec, para, text

ENDS = ("load", "unload")
COLUMNS = records.Columns(
    what="shipment", key="code", required=("code", "load_location", "unload_location"),
    optional=("commodity", "car_type", "description",
              *(f"{end}_{part}" for end in ENDS for part in ("station", "track", "spot", "color"))))


@dataclass(frozen=True)
class Bill:
    """What one label prints. Blank text prints a dash."""
    kind: str                  # empty | freight
    code: str = ""
    to_location: str = ""
    station: str = ""
    track: str = ""
    spot: str = ""
    car_type: str = ""
    commodity: str = ""
    description: str = ""      # printed on an empty bill
    from_location: str = ""    # printed on a freight bill, with from_station
    from_station: str = ""
    accent: str = DIVIDER_CLR  # the bar under the title, RRGGBB
    logo: Path | None = None   # the station's own or waybills.logo; None prints the railroad's


# ---- the records

def check_shipments(rows: list[dict], cfg: Config, labels: list[str] | None = None) -> list[dict]:
    """The records with every column present; stops with the row and column of the first mistake."""
    done = records.check(rows, COLUMNS, labels)
    for i, row in enumerate(done):
        for end in ENDS:
            color = row[f"{end}_color"]
            if color and color.lower() not in cfg.waybill_colors:
                raise SystemExit(f"{records.label(i, row, COLUMNS, labels)}: {end}_color {color!r} is not one of "
                                 f"{', '.join(sorted(cfg.waybill_colors))}. Add it to waybills.colors in cards.toml.")
    return done


def read_shipments(path: Path, cfg: Config) -> list[dict]:
    """The shipments of a JSON or CSV file, checked. Each code may be there once."""
    rows, labels = records.read(path, COLUMNS)
    done = check_shipments(rows, cfg, labels)
    seen: dict[str, str] = {}
    for row, where in zip(done, labels):
        if row["code"] in seen:
            raise SystemExit(f"{where}: code {row['code']} is already used by {seen[row['code']]}")
        seen[row["code"]] = where
    return done


def select_shipments(shipments: list[dict], codes: list[str]) -> list[dict]:
    """The shipments codes names, in that order, once for each time a code is named."""
    by_code = {s["code"]: s for s in shipments}
    unknown = [c for c in dict.fromkeys(codes) if c not in by_code]
    if unknown:
        raise SystemExit(f"No shipment {', '.join(unknown)}")
    return [by_code[c] for c in codes]


# ---- the bills

def _logo(station: str, cfg: Config) -> Path | None:
    own = cfg.waybill_logos.get(station)
    path = own or cfg.waybill_logo
    if path is not None and not path.is_file():
        setting = f"waybills.logos {station!r}" if own else "waybills.logo"
        raise SystemExit(f"cards.toml: {setting}: there is no file {path}")
    return path


def _bill(kind: str, end: str, shipment: dict, cfg: Config) -> Bill:
    track, spot = shipment[f"{end}_track"], shipment[f"{end}_spot"]
    if cfg.waybill_staging_in_out and track.lower() == "staging":
        track, spot = "STAGING", "IN" if kind == "empty" else "OUT"
    station, color = shipment[f"{end}_station"], shipment[f"{end}_color"].lower()
    return Bill(
        kind=kind, code=shipment["code"], to_location=shipment[f"{end}_location"], station=station,
        track=track, spot=spot, car_type=shipment["car_type"], commodity=shipment["commodity"],
        description=shipment["description"], from_location=shipment["load_location"],
        from_station=shipment["load_station"], accent=cfg.waybill_colors[color] if color else DIVIDER_CLR,
        logo=_logo(station, cfg))


def empty_bill(shipment: dict, cfg: Config) -> Bill:
    """The empty car goes to the loading station. shipment is a record from check_shipments."""
    return _bill("empty", "load", shipment, cfg)


def freight_bill(shipment: dict, cfg: Config) -> Bill:
    """The load goes to the unloading station. shipment is a record from check_shipments."""
    return _bill("freight", "unload", shipment, cfg)


def blank_bill(cfg: Config) -> Bill:
    """A freight bill to fill in by hand; these fill the last page."""
    return Bill(kind="freight", accent=cfg.waybill_colors["lightgrey"])


def bills_for(rows: list[dict], cfg: Config) -> list[Bill]:
    """An empty and a freight bill for each shipment, in order."""
    return [make(s, cfg) for s in check_shipments(rows, cfg) for make in (empty_bill, freight_bill)]


def build_waybills(rows: list[dict], out: Path, cfg: Config) -> Path:
    """Write the bills of these shipments to out (.docx), the last page filled with blank bills."""
    bills = bills_for(rows, cfg)
    spec = layout.sheet_spec(cfg)
    bills += [blank_bill(cfg)] * (-len(bills) % (spec.columns * spec.rows))
    return layout.write_sheet(bills, build_bill, out, cfg)


# ---- the label. Row heights in twips, top to bottom; the spacer takes what the frame has left.
H_HEADER = 820
H_ACCENT = 90
H_DEST = 1180
H_DEST_WRAPPED = 1320   # a station printed on two lines or more
H_BODY = 1530
H_CODE = 160
H_CODE_TO_FORM = 280
H_FORM = 120
H_SPACER_MIN = 40
FRAME_CLEARANCE = 160   # keeps the last row off the frame's stroke
LOGO_W = 820
FIELD_LABEL_W = 1100
STATION_LOGO_W_IN = 0.52
RAILROAD_LOGO_W_IN = 0.48


def split_on_commas(s: str) -> list[str]:
    """One line for each part between commas. A comma in brackets does not split, and the text in
    brackets never wraps: 'Hilltop Mine, Loader' is two lines, 'Acme (Dover, OH)' is one."""
    parts = (p.strip() for p in re.split(r",(?![^()]*\))", s))
    return [re.sub(r"\([^)]+\)", lambda m: m.group().replace(" ", "\u00a0"), p) for p in parts if p]


def _lines(p, lines: list[str], **style) -> None:
    for i, line in enumerate(lines or ["—"]):
        if i:
            p.add_run().add_break()
        text(p.add_run(), line, color=VALUE_CLR, **style)


def _picture(p, path: Path, width_in: float) -> None:
    p.add_run().add_picture(layout.print_size(path, width_in), width=Inches(width_in))


def _header(row, bill: Bill, dims: CardSize, cfg: Config) -> None:
    c_head = layout.section(row, H_HEADER, dims, top=16, bottom=8, valign=WD_ALIGN_VERTICAL.CENTER)
    title_w = dims.content_w - LOGO_W
    h_logo, h_title = layout.two_columns(c_head, LOGO_W, title_w)
    layout.pad(h_logo, left=30)
    h_logo.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = h_logo.paragraphs[0]
    para(p, align=WD_ALIGN_PARAGRAPH.LEFT)
    if bill.logo is not None:
        _picture(p, bill.logo, STATION_LOGO_W_IN)
    elif cfg.logo is not None and cfg.logo.is_file():
        _picture(p, cfg.logo, RAILROAD_LOGO_W_IN)
    else:
        text(p.add_run(), cfg.short_name, bold=True, size=7)

    layout.pad(h_title, left=80)
    h_title.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = layout.ruled_title(h_title, title_w - 80, 28)
    text(p.add_run(), bill.kind.upper(), bold=True, size=11)
    layout.tighten_cell(c_head)


def _destination(row, height: int, bill: Bill, station: list[str], dims: CardSize) -> None:
    c_dest = layout.section(row, height, dims, top=40, bottom=20)
    inner = layout.inset_box(c_dest, dims.content_w)
    layout.pad(inner, top=50, bottom=50, left=60, right=60)
    inner.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    spot = "  ·  ".join(part for part in (bill.track, bill.spot) if part)
    for i, (label, lines, bold, points) in enumerate((
            ("TO: ", [bill.to_location or "—"], True, 9), ("STATION: ", station, False, 7),
            ("TRACK / SPOT: ", [spot or "—"], False, 7))):
        p = inner.add_paragraph() if i else inner.paragraphs[0]
        para(p, align=WD_ALIGN_PARAGRAPH.CENTER, before=1, after=1)
        text(p.add_run(), label, bold=True, size=6, color=LABEL_CLR)
        _lines(p, lines, bold=bold, size=points)
    layout.tighten_cell(c_dest)


def _fields(bill: Bill) -> list[tuple[str, list[str]]]:
    """The rows of the lower table: what to load on an empty bill, what it carries on a freight bill."""
    car_type, commodity = [bill.car_type or "—"], [bill.commodity or "—"]
    if bill.kind == "empty":
        return [("ASSIGNMENT", ["Empty car to load"]), ("CAR TYPE", car_type), ("LOADS", commodity),
                ("SHIPMENT", split_on_commas(bill.description))]
    return [("CONTENTS", commodity), ("CAR TYPE", car_type), ("FROM", [bill.from_location or "—"]),
            ("FROM STA.", split_on_commas(bill.from_station))]


def _body(row, bill: Bill, dims: CardSize) -> None:
    c_body = layout.section(row, H_BODY, dims, top=30, bottom=10)
    fields = _fields(bill)
    value_w = dims.content_w - FIELD_LABEL_W
    data = c_body.add_table(rows=len(fields), cols=2)
    layout.tbl_width_dxa(data, dims.content_w, center=True)
    layout.grid(data, [FIELD_LABEL_W, value_w])
    layout.borders(data, outer=INNER_BORDER, inner_h=INNER_BORDER, color=DIVIDER_CLR)
    for table_row, (label, lines) in zip(data.rows, fields):
        c_label, c_value = table_row.cells
        layout.width(c_label, FIELD_LABEL_W)
        layout.width(c_value, value_w)
        layout.pad(c_label, top=24, bottom=24, left=40, right=20)
        layout.pad(c_value, top=24, bottom=24, left=30, right=30)
        for c in (c_label, c_value):
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            para(c.paragraphs[0], align=WD_ALIGN_PARAGRAPH.LEFT)
        text(c_label.paragraphs[0].add_run(), label, size=6, color=LABEL_CLR)
        length = len(" ".join(lines))  # smaller type for a longer value, so it fits
        _lines(c_value.paragraphs[0], lines, bold=True, size=5.5 if length > 28 else 6.5 if length > 18 else 7.5)
    layout.tighten_cell(c_body)


def _gap(row, height: int, dims: CardSize) -> None:
    layout.exact_line(layout.section(row, height, dims, side=0).paragraphs[0], 20)


def _centred(row, height: int, dims: CardSize, line: str, *, bottom: int, valign, **style) -> None:
    p = layout.section(row, height, dims, bottom=bottom, valign=valign).paragraphs[0]
    para(p, align=WD_ALIGN_PARAGRAPH.CENTER)
    text(p.add_run(), line, **style)


def build_bill(cell, bill: Bill, idx: int, spec: SheetSpec, cfg: Config) -> None:
    """Draw one bill into a sheet slot. Extra slot height goes to the gap above the shipment code."""
    dims = layout.card_size(spec)
    station = split_on_commas(bill.station)
    h_dest = H_DEST_WRAPPED if len(station) > 1 else H_DEST
    used = H_HEADER + H_ACCENT + h_dest + H_BODY + H_CODE + H_CODE_TO_FORM + H_FORM
    spacer = round(dims.frame_h_pt * 20) - FRAME_CLEARANCE - used

    rows = layout.card_table(cell, idx, 8, dims).rows
    _header(rows[0], bill, dims, cfg)
    bar = layout.section(rows[1], H_ACCENT, dims)
    layout.shade(bar, bill.accent)
    bar.paragraphs[0].paragraph_format.space_after = 0
    _destination(rows[2], h_dest, bill, station, dims)
    _body(rows[3], bill, dims)
    _gap(rows[4], max(H_SPACER_MIN, spacer), dims)
    _centred(rows[5], H_CODE, dims, bill.code or "—", bottom=0, valign=WD_ALIGN_VERTICAL.CENTER, bold=True,
             size=7.5, color=VALUE_CLR if bill.code else (120, 120, 120))
    _gap(rows[6], H_CODE_TO_FORM, dims)
    _centred(rows[7], H_FORM, dims, cfg.waybill_form, bottom=6, valign=WD_ALIGN_VERTICAL.BOTTOM, size=5,
             color=(100, 100, 100))
    layout.minimize_cell_tail(cell)  # keep all nine on one page

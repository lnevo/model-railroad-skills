"""Train cards: the car card with a list of work orders and ruled lines in place of the picture.

train_cards takes plain records, so another program can call it; the cards go to layout.build_sheet,
alone or after the cars'.
"""
from __future__ import annotations

from pathlib import Path

from . import records
from .layout import WORK_ORDER_LINES, Card

COLUMNS = records.Columns(what="train", key="road_number", required=("road_name", "road_number"),
                          optional=("type", "description", "orders"), lists=("orders",))


def check_trains(rows: list[dict], labels: list[str] | None = None) -> list[dict]:
    """The records with every column present; stops with the row and column of the first mistake."""
    done = records.check(rows, COLUMNS, labels)
    for i, row in enumerate(done):
        if len(row["orders"]) > WORK_ORDER_LINES:
            raise SystemExit(f"{records.label(i, row, COLUMNS, labels)}: orders has {len(row['orders'])} lines; "
                             f"a card holds {WORK_ORDER_LINES}")
    return done


def read_trains(path: Path) -> list[dict]:
    """The trains of a JSON or CSV file, checked."""
    return check_trains(*records.read(path, COLUMNS))


def train_cards(rows: list[dict]) -> list[Card]:
    """A card for each record, in order. A blank type prints TRAIN, a blank description a dash."""
    return [Card(kind="train", type_label=(row["type"] or "TRAIN").upper(), road_name=row["road_name"],
                 road_number=row["road_number"], description=row["description"] or "—", image=None,
                 orders=row["orders"]) for row in check_trains(rows)]

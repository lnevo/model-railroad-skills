"""Waybills and train cards: the lists they read, what they print, and the errors."""
import json
import unittest
from unittest import mock

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches
from PIL import Image

from helpers import CardFolder
from test_cli import InFolder, run
from cards import cli, config, layout, trains, waybills

SHIPMENT = {"code": "COAL-1", "commodity": "Coal", "car_type": "Hopper", "description": "Hilltop Mine to Riverside",
            "load_location": "MINE", "load_station": "Hilltop Mine, Loader", "load_track": "staging", "load_spot": "2",
            "load_color": "Green", "unload_location": "POWER", "unload_station": "Riverside Power (Dover, OH)",
            "unload_track": "Staging", "unload_spot": "2", "unload_color": ""}
TRAIN = {"road_name": "Valley Central", "road_number": "VC-7", "description": "Hilltop turn",
         "orders": ["1. Lift the empties.", "    at the yard."]}


def shipment(**over) -> dict:
    return {**SHIPMENT, **over}


def slots(path) -> list[list[str]]:
    """The lines of text in each card slot of a .docx, in order."""
    return [[("".join(t.text or "\n" for t in p.iter(qn("w:t"), qn("w:br")))) for p in cell._tc.iter(qn("w:p"))
             if p.find(f".//{qn('w:t')}") is not None]
            for table in Document(path).tables for row in table.rows for cell in row.cells]


class Case(InFolder, CardFolder):
    def setUp(self):
        super().setUp()
        self.enter(self.tmp)

    def write(self, name: str, data) -> str:
        (self.tmp / name).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return name

    def refused(self, *words, call=None, argv=None):
        with self.assertRaises(SystemExit) as err:
            call() if call else cli.main(argv)
        for word in words:
            self.assertIn(word, str(err.exception))


class Bills(Case):
    def test_the_two_bills(self):
        empty, freight = waybills.bills_for([SHIPMENT], self.cfg)
        self.assertEqual((empty.kind, empty.to_location, empty.station), ("empty", "MINE", "Hilltop Mine, Loader"))
        self.assertEqual(empty.accent, self.cfg.waybill_colors["green"])
        self.assertEqual((freight.kind, freight.to_location, freight.from_location), ("freight", "POWER", "MINE"))
        self.assertEqual(freight.accent, layout.DIVIDER_CLR)  # no color

    def test_the_staging_rule_is_off_unless_set(self):
        spots = [(b.track, b.spot) for b in waybills.bills_for([SHIPMENT], self.cfg)]
        self.assertEqual(spots, [("staging", "2"), ("Staging", "2")])
        cfg = config.from_dict({"waybills": {"staging_in_out": True}}, self.tmp)
        rows = [SHIPMENT, shipment(load_track="Lead", unload_track="Lead")]
        self.assertEqual([(b.track, b.spot) for b in waybills.bills_for(rows, cfg)],
                         [("STAGING", "IN"), ("STAGING", "OUT"), ("Lead", "2"), ("Lead", "2")])

    def test_logos(self):
        for name in ("rr", "all", "mine"):
            Image.new("RGB", (60, 60), "navy").save(self.tmp / f"{name}.png")
        cfg = config.from_dict({"railroad": {"logo": "rr.png"}, "waybills": {
            "logo": "all.png", "logos": {"Hilltop Mine, Loader": "mine.png"}}}, self.tmp)
        self.assertEqual([b.logo.name for b in waybills.bills_for([SHIPMENT], cfg)], ["mine.png", "all.png"])
        doc = Document(waybills.build_waybills([SHIPMENT], self.tmp / "w.docx", cfg))
        widths = [s.width for s in doc.inline_shapes]
        self.assertEqual((widths.count(Inches(0.52)), widths.count(Inches(0.48))), (2, 7))  # blanks: the railroad's

    def test_a_logo_that_is_not_there_is_named(self):
        cfg = config.from_dict({"waybills": {"logos": {"Hilltop Mine, Loader": "gone.png"}}}, self.tmp)
        self.refused("waybills.logos 'Hilltop Mine, Loader'", "gone.png",
                     call=lambda: waybills.bills_for([SHIPMENT], cfg))
        cfg = config.from_dict({"waybills": {"logo": "gone.png"}}, self.tmp)
        self.refused("waybills.logo:", call=lambda: waybills.bills_for([SHIPMENT], cfg))

    def test_lines_break_after_commas_outside_brackets(self):
        self.assertEqual(waybills.split_on_commas("Hilltop Mine, Loader"), ["Hilltop Mine", "Loader"])
        self.assertEqual(waybills.split_on_commas("Acme (Dover, OH)"), ["Acme (Dover,\u00a0OH)"])
        self.assertEqual(waybills.split_on_commas(" , "), [])


class WaybillSheet(Case):
    def test_what_prints(self):
        empty, freight, blank = slots(waybills.build_waybills([SHIPMENT], self.tmp / "w.docx", self.cfg))[:3]
        self.assertEqual(empty, [
            "TVR", "EMPTY", "TO: MINE", "STATION: Hilltop Mine\nLoader", "TRACK / SPOT: staging  ·  2",
            "ASSIGNMENT", "Empty car to load", "CAR TYPE", "Hopper", "LOADS", "Coal", "SHIPMENT",
            "Hilltop Mine to Riverside", "COAL-1", "Form WB-1    Rev A"])
        self.assertEqual(freight, [
            "TVR", "FREIGHT", "TO: POWER", "STATION: Riverside Power (Dover,\u00a0OH)", "TRACK / SPOT: Staging  ·  2",
            "CONTENTS", "Coal", "CAR TYPE", "Hopper", "FROM", "MINE", "FROM STA.", "Hilltop Mine\nLoader", "COAL-1",
            "Form WB-1    Rev A"])
        self.assertEqual(blank[1:5], ["FREIGHT", "TO: —", "STATION: —", "TRACK / SPOT: —"])

    def test_the_last_page_is_full_and_frames_are_numbered(self):
        rows = [shipment(code=str(i)) for i in range(5)]  # ten bills
        doc = Document(waybills.build_waybills(rows, self.tmp / "w.docx", self.cfg))
        frames = [e.get("id") for e in doc.element.body.iter("{urn:schemas-microsoft-com:vml}roundrect")]
        self.assertEqual(frames, [f"cardframe{i}" for i in range(18)])

    def test_the_rows_fit_the_frame_on_any_slot(self):
        for slot_h in (3.54, 3.8):
            cfg = config.from_dict({"sheet": {"slot_h": slot_h}}, self.tmp)
            doc = Document(waybills.build_waybills([SHIPMENT], self.tmp / "w.docx", cfg))
            card = doc.tables[0].rows[0].cells[0].tables[0]
            heights = [int(h.get(qn("w:val"))) for h in card._tbl.iterchildren(qn("w:tr"))
                       for h in h.iter(qn("w:trHeight"))]
            frame = layout.card_size(layout.sheet_spec(cfg)).frame_h_pt * 20
            self.assertEqual(sum(heights), round(frame) - waybills.FRAME_CLEARANCE)

    def test_a_file_that_cannot_be_written(self):
        self.refused("Cannot write", call=lambda: waybills.build_waybills([SHIPMENT], self.tmp, self.cfg))


class WaybillCommand(Case):
    def codes(self, name):
        return [lines[-2] for lines in slots(self.tmp / name)]

    def test_json_and_csv_print_the_same(self):
        self.write("s.json", [SHIPMENT])
        self.write("s.csv", "\ufeff" + ",".join(SHIPMENT) + "\r\n" + ",".join(f'"{v}"' for v in SHIPMENT.values())
                   + "\r\n,,,,,,,,,,,,,\r\n")
        self.assertIn("1 empty and 1 freight bills", run("waybills", "s.json", "--out", "a.docx"))
        run("waybills", "s.csv", "--out", "b.docx")
        self.assertEqual(slots(self.tmp / "a.docx"), slots(self.tmp / "b.docx"))

    def test_only_prints_a_pair_each_time_a_code_is_named(self):
        self.write("s.json", [shipment(code=c) for c in "ABC"])
        run("waybills", "s.json", "--only", "C, A,C", "--out", "a.docx")
        self.assertEqual(self.codes("a.docx"), ["C", "C", "A", "A", "C", "C", "—", "—", "—"])

    def test_the_default_file(self):
        self.write("s.json", [SHIPMENT])
        run("waybills", "s.json")
        self.assertEqual(len(list(self.paths.output.glob("waybills_*.docx"))), 1)

    def test_an_empty_list_writes_nothing(self):
        self.write("s.json", [])
        self.assertIn("Nothing was written", run("waybills", "s.json"))
        self.assertEqual(list(self.paths.output.iterdir()), [])

    def test_only_refuses_unknown_and_no_codes(self):
        self.write("s.json", [SHIPMENT])
        self.refused("No shipment X, Y", argv=["waybills", "s.json", "--only", "X,COAL-1,Y,X"])
        self.refused("--only needs", argv=["waybills", "s.json", "--only", " , "])

    def test_json_errors_name_the_row_and_the_column(self):
        for bad, words in (
                (shipment(load_spot=3), ("shipment 2 (COAL-1): load_spot must be text",)),
                (shipment(unload_color="mauve"), ("shipment 2 (COAL-1): unload_color 'mauve'", "lightgrey")),
                (shipment(unload_location=" "), ("shipment 2 (COAL-1): unload_location is missing",)),
                (shipment(code=None), ("shipment 2: code is missing",)),
                (shipment(wheels="8"), ("shipment 2 (COAL-1): unknown column wheels",)),
                (shipment(commodity="Coal\x07"), ("shipment 2 (COAL-1): commodity", "cannot print")),
                (shipment(code="A"), ("shipment 2: code A is already used by", "shipment 1")),
                ("COAL-1", ("shipment 2: expected an object",))):
            with self.subTest(words[0]):
                self.write("s.json", [shipment(code="A"), bad])
                self.refused("s.json", *words, argv=["waybills", "s.json"])
        self.assertEqual(list(self.paths.output.iterdir()), [])

    def test_csv_errors_name_the_row(self):
        head = "code,load_location,unload_location,load_color\n"
        for content, words in (
                (head + "A,X,Y,\n\nB,X,Y,mauve\n", ("row 4 (B)", "load_color")),
                (head + "A,X,Y\n", ("row 2 has 3 values for 4 columns",)),
                ("code,load_location\nA,X\n", ("no column unload_location",)),
                ("code,load_location,unload_location,colour\n", ("unknown column colour",)),
                ("code,code,load_location,unload_location\n", ("more than one column code",)),
                (head + 'A,"X,Y,\n', ("not valid CSV",)),
                ("", ("is empty",))):
            with self.subTest(words[0]):
                self.write("s.csv", content)
                self.refused("s.csv", *words, argv=["waybills", "s.csv"])

    def test_files_that_cannot_be_read(self):
        (self.tmp / "latin.csv").write_bytes(b"code\xe9\n")
        for name, content, word in (("s.json", "[", "not valid JSON"), ("s.json", "{}", "expected a list of shipments"),
                                    ("s.txt", "", ".json or .csv")):
            self.write(name, content)
            self.refused(name, word, argv=["waybills", name])
        self.refused("Cannot read gone.csv", argv=["waybills", "gone.csv"])
        self.refused("not UTF-8", argv=["waybills", "latin.csv"])


class WaybillSettings(Case):
    def test_colors_add_to_the_defaults(self):
        cfg = config.from_dict({"waybills": {"colors": {"Teal": "#008080", "red": "aa0000"}}}, self.tmp)
        self.assertEqual((cfg.waybill_colors["teal"], cfg.waybill_colors["red"]), ("008080", "AA0000"))
        self.assertIn("lightgrey", cfg.waybill_colors)

    def test_bad_values_are_refused(self):
        for bad, word in (({"colors": {"teal": "08080"}}, "waybills.colors 'teal'"), ({"form": 3}, "waybills.form"),
                          ({"logo": False}, "waybills.logo"), ({"logos": {"Mine": 3}}, "waybills.logos 'Mine'"),
                          ({"staging_in_out": "yes"}, "waybills.staging_in_out"), ({"fom": ""}, "waybills.fom")):
            with self.subTest(word):
                self.refused(word, call=lambda: config.from_dict({"waybills": bad}, self.tmp))


class TrainCards(Case):
    def test_orders_then_ruled_lines_in_place_of_the_picture(self):
        card = slots(layout.build_sheet(trains.train_cards([TRAIN]), self.tmp / "t.docx", self.cfg))[0]
        rule = "_" * 44  # 46 wrap on the poker card
        self.assertEqual(card, ["TVR", "TRAIN", "WORK ORDERS", "1. Lift the empties.", "    at the yard.", *[rule] * 5,
                                "ROAD NAME:", "Valley Central", "ROAD NUMBER:", "VC-7", "DESCRIPTION:", "Hilltop turn",
                                self.cfg.form])

    def test_a_full_list_keeps_one_ruled_line_and_no_list_is_all_lines(self):
        full, none = trains.train_cards([{**TRAIN, "orders": ["x"] * 7}, {"road_name": "VC", "road_number": "EXTRA"}])
        self.assertEqual((none.type_label, none.description, none.orders), ("TRAIN", "—", ()))
        cards = slots(layout.build_sheet([full, none], self.tmp / "t.docx", self.cfg))
        self.assertEqual([sum(line.startswith("___") for line in c) for c in cards[:2]], [1, 7])

    def test_the_command_reads_json_and_csv(self):
        self.write("t.json", [{**TRAIN, "orders": ["one", "two"], "type": "Streetcar"}])
        self.write("t.csv", "road_name,road_number,description,type,orders\n"
                            "Valley Central,VC-7,Hilltop turn,Streetcar,one | two\n")
        self.assertIn("1 train cards", run("trains", "t.json", "--out", "a.docx"))
        run("trains", "t.csv", "--out", "b.docx")
        self.assertEqual(slots(self.tmp / "a.docx"), slots(self.tmp / "b.docx"))
        self.assertIn("STREETCAR", slots(self.tmp / "a.docx")[0])
        run("trains", "t.csv")
        self.assertEqual(len(list(self.paths.output.glob("trains_*.docx"))), 1)
        self.write("none.json", [])
        with mock.patch.object(layout, "build_sheet") as build:
            self.assertIn("Nothing was written", run("trains", "none.json"))
        build.assert_not_called()

    def test_errors_name_the_row_and_the_column(self):
        for bad, words in (
                ({**TRAIN, "orders": ["x"] * 8}, ("train 1 (VC-7): orders has 8 lines", "holds 7")),
                ({**TRAIN, "orders": "one"}, ("train 1 (VC-7): orders must be a list",)),
                ({**TRAIN, "orders": ["one", 2]}, ("train 1 (VC-7): orders line 2 must be text",)),
                ({**TRAIN, "road_name": ""}, ("train 1 (VC-7): road_name is missing",))):
            with self.subTest(words[0]):
                self.write("t.json", [bad])
                self.refused("t.json", *words, argv=["trains", "t.json"])
                self.refused(*words, call=lambda: trains.train_cards([bad]))


if __name__ == "__main__":
    unittest.main()

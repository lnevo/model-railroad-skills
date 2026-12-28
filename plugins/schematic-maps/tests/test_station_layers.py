"""`station_layers`: a station for each plan layer whose name matches a pattern."""
import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import helpers
from schematic import cli, detail, edits, le, sheet, stations
from schematic.core import SchematicError
from test_any_graph import EAST, WEST, layer, part, turnout, write


def node(label, district, kind="switch"):
    return dict(kind=kind, label=label, district=district)


def edge(u, v, district):
    return dict(u=u, v=v, district=district)


def graph():
    """Town 1 has switches 1 and 2, Town 2 only a spur off switch 3, which is on the main."""
    return dict(nodes={"a": node("1", "Town 1 - Mill"), "b": node("2", "Town 1 - Mill"), "c": node("3", "Main"),
                       "x": dict(kind="end", label="")},
                edges=[edge("a", "b", "Town 1 - Mill"), edge("b", "c", "Main"), edge("c", "x", "Town 2 - Quarry")])


def made(opts, *more):
    """({station: switches} of each input, the log) for (options, graph) pairs; the first graph is graph()."""
    pairs = [(opts, graph()), *more]
    optlist = [o for o, _ in pairs]
    log = stations.from_layers([g for _, g in pairs], optlist, [f"in{i}" for i in range(len(pairs))])
    stations.check(optlist)
    return [o.get("stations") for o in optlist], log


class Rule(unittest.TestCase):
    def test_a_layer_is_a_station_of_its_switches_or_of_those_its_track_hangs_off(self):
        (got,), log = made({"station_layers": {"match": "Town * - *", "name_after": " - "}})
        self.assertEqual(got, {"Mill": ["1", "2"], "Quarry": ["3"]})
        self.assertIn("station Mill (layer Town 1 - Mill): switches 1, 2", log)
        self.assertIn("station Quarry (layer Town 2 - Quarry): switches 3, which its track runs from", log)

    def test_without_name_after_the_whole_layer_name_is_the_station(self):
        for match in ("Town 1*", ["Town 1*"], {"match": "Town 1*"}):
            self.assertEqual(made({"station_layers": match})[0], [{"Town 1 - Mill": ["1", "2"]}], match)

    def test_without_the_key_nothing_changes(self):
        self.assertEqual(made({"stations": {"Y": ["1"]}}), ([{"Y": ["1"]}], []))
        self.assertEqual(made({}), ([None], []))

    def test_a_layer_without_the_text_keeps_its_name_and_says_so(self):
        (got,), log = made({"station_layers": {"match": ["Main", "Town 1*"], "name_after": " - "}})
        self.assertEqual(got, {"Main": ["3"], "Mill": ["1", "2"]})
        self.assertTrue(any("'Main' has no ' - '" in line for line in log))

    def test_a_written_station_stands(self):
        (got,), log = made({"stations": {"Mill": ["1"]}, "station_layers": {"match": "Town*", "name_after": " - "}})
        self.assertEqual(got, {"Mill": ["1"], "Quarry": ["3"]})
        self.assertTrue(any("which stands" in line for line in log))

    def test_the_options_given_are_not_shared_or_changed(self):
        before = dict(sheet.DEFAULTS["stations"])
        made(dict(sheet.DEFAULTS, station_layers="Town*"))
        self.assertEqual(sheet.DEFAULTS["stations"], before)

    def test_layers_of_one_name_make_one_station(self):
        g = graph()
        g["nodes"]["c"]["district"] = "Lead - Mill"
        (_, got), _ = made({}, ({"station_layers": {"match": "* - Mill", "name_after": " - "}}, g))
        self.assertEqual(got, {"Mill": ["1", "2", "3"]})

    def test_a_station_over_two_inputs_is_one_definition_given_where_it_has_a_switch(self):
        rule = {"match": "Town*", "name_after": " - "}
        other = dict(nodes={"d": node("9", "Town 1 - Mill"), "e": node("8", "Town 3 - Dock")}, edges=[])
        (one, two), _ = made({"station_layers": rule}, ({"station_layers": rule}, other))
        self.assertEqual(one, {"Mill": ["1", "2", "9"], "Quarry": ["3"]})
        self.assertEqual(two, {"Mill": ["1", "2", "9"], "Dock": ["8"]})

    def test_an_input_with_a_switch_of_the_same_number_does_not_get_the_station(self):
        other = dict(nodes={"d": node("1", "Yard"), "e": node("5", "Town 4 - Pier")}, edges=[])
        (one, two), _ = made({"station_layers": "Town*"}, ({"station_layers": "Town*"}, other))
        self.assertEqual(sorted(one), ["Town 1 - Mill", "Town 2 - Quarry"])
        self.assertEqual(two, {"Town 4 - Pier": ["5"]})

    def test_every_run_of_a_layer_with_track_only_gives_its_switches(self):
        g = graph()
        g["nodes"]["y"] = dict(kind="end", label="")
        g["edges"].append(edge("b", "y", "Town 2 - Quarry"))
        (_, got), _ = made({}, ({"station_layers": "Town 2*"}, g))
        self.assertEqual(got, {"Town 2 - Quarry": ["3", "2"]})

    def test_a_sheet_wide_pattern_needs_a_match_in_one_input_only(self):
        other = dict(nodes={"d": node("9", "Yard")}, edges=[])
        (one, two), _ = made({"station_layers": "Town 1*"}, ({"station_layers": "Town 1*"}, other))
        self.assertEqual((one, two), ({"Town 1 - Mill": ["1", "2"]}, None))
        with self.assertRaisesRegex(SchematicError, "in0, in1: .*'Dock' matches no layer .*Main, .*Yard"):
            made({"station_layers": "Dock"}, ({"station_layers": "Dock"}, other))
        with self.assertRaisesRegex(SchematicError, "in1: .*'Town 1.' matches no layer .layers with track: Yard"):
            made({}, ({"station_layers": "Town 1*"}, other))

    def test_switches_on_a_layer_in_one_input_win_over_its_bare_track_in_another(self):
        other = dict(nodes={"d": node("9", "Main"), "x": dict(kind="end")}, edges=[edge("d", "x", "Town 1 - Mill")])
        (one, two), _ = made({"station_layers": "Town 1*"}, ({"station_layers": "Town 1*"}, other))
        self.assertEqual((one, two), ({"Town 1 - Mill": ["1", "2"]}, None))

    def test_what_cannot_be_drawn_is_said(self):
        g = dict(nodes={"a": node("", "Town A"), "b": node("6", "Town B", "dx")}, edges=[])
        (_, got), log = made({}, ({"station_layers": "Town*"}, g))
        self.assertEqual(got, {"Town B": ["6"]})
        text = "\n".join(log)
        self.assertIn("a switch of station Town A has no number", text)
        self.assertIn("station Town A (layer Town A): not made", text)
        self.assertIn("only double crossovers", text)

    def test_bad_settings_stop(self):
        for bad, msg in (("Spare*", r"'Spare\*' matches no layer \(layers with track: Main, Town 1"),
                         (["Town*", "town*"], r"'town\*' matches no layer"),
                         ([], "pattern or a list"), (5, "pattern or a list"), (" ", "pattern or a list"),
                         ([1], "pattern or a list"), ({"name_after": "-"}, "needs `match`"),
                         ({"match": "Town*", "side": "top"}, "side"),
                         ({"match": "Town*", "name_after": ""}, "name_after must be"),
                         ({"match": "Town*", "name_after": None}, "name_after must be"),
                         ({"match": "Town 1*", "name_after": "Mill"}, "leaves no station name")):
            with self.assertRaisesRegex(SchematicError, "in0.*" + msg, msg=bad):
                made({"station_layers": bad})
        with self.assertRaisesRegex(SchematicError, "stations must be an object"):
            made({"station_layers": "Town*", "stations": ["1"]})

    def test_a_graph_without_layers_stops(self):
        g = dict(nodes={"a": dict(kind="switch", label="1")}, edges=[])
        with self.assertRaisesRegex(SchematicError, "layers with track: none"):
            made({}, ({"station_layers": "Town*"}, g))


class Overrides(unittest.TestCase):
    def test_an_added_and_a_moved_switch_lie_on_the_layer_of_their_new_track(self):
        g = copy.deepcopy(helpers.graph())
        opts = sheet.options("example", helpers.folder())
        edits.apply_edits(g, opts["edits"])
        added = next(d for d in g["nodes"].values() if d.get("label") == "8")
        self.assertIn(added["district"], {e["district"] for e in g["edges"]})
        x = next(n for n, d in g["nodes"].items() if d.get("label") == "11")
        t = next(e for e in g["edges"] if x not in (e["u"], e["v"]) and e["cm"] > 20)
        t["district"] = "Elsewhere"
        edits.set_in(g, x, t, t["u"], 10, True)
        self.assertEqual(g["nodes"][x]["district"], "Elsewhere")


class MovedSwitch(unittest.TestCase):
    def test_the_panel_names_a_station_of_a_moved_switch(self):
        """A moved switch is labelled 11*, and so is it in a station made from its layer."""
        n = next(n for t, b, _ in helpers.build().bands for n, d in b["nodes"].items() if d.get("label") == "11")
        bands = [(t, b, dict(o, stations={"Yard": ["11*"]})) for t, b, o in helpers.relabelled(n, "11*")
                 if t.startswith("Lower")]
        self.assertIn("YARD", [lb["text"] for lb in le.panel(bands).labels if lb["kind"] == "station"])


class Drawn(unittest.TestCase):
    """The made-up .any plan, read by `plan` and drawn by `draw` with nothing between them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        write(self.tmp, b"".join([
            b"\x00" * 16, layer(100, "Zone 1 - Mill"),
            turnout(100.0, 100.0, 1),
            layer(200, "Main"),
            part((120.0, 100.0, WEST), (250.0, 100.0, EAST), flex=True),
            turnout(270.0, 100.0, -1),
            layer(300, "Zone 2 - Quarry"),
            part((270.0, 100.0, WEST), (400.0, 100.0, EAST), flex=True)]))
        self.run_cli("plan", self.tmp / "plan.any", self.tmp / "g.json")

    def run_cli(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cli.run([str(a) for a in args]), code, err.getvalue())
        return out.getvalue() + err.getvalue()

    def prefs(self, **prefs):
        (self.tmp / "one.preferences.json").write_text(json.dumps(prefs))

    def draw(self, code=0):
        text = self.run_cli("draw", self.tmp / "o.svg", "--data", self.tmp, f"{self.tmp / 'g.json'}:one", code=code)
        return text, (self.tmp / "o.svg").read_text() if code == 0 else ""

    RULE = {"match": "Zone *", "name_after": " - "}

    def test_the_sheet_is_the_one_the_written_stations_draw(self):
        self.prefs(station_layers=self.RULE, station_side={"Mill": "top"})
        text, by_layer = self.draw()
        self.assertEqual(text.count("station Mill (layer Zone 1 - Mill): switches T0"), 1)
        self.assertIn("MILL", by_layer)
        self.assertIn("QUARRY", by_layer)
        self.prefs(stations={"Mill": ["T0"], "Quarry": ["T2"]}, station_side={"Mill": "top"})
        self.assertEqual(self.draw()[1], by_layer)

    def test_numbers_are_those_after_the_overrides(self):
        (self.tmp / "one.plan_overrides.json").write_text(json.dumps(
            {"edits": [{"op": "relabel", "places": [{"cm": [110, 100], "label": "7"}]}]}))
        self.prefs(station_layers=self.RULE)
        self.assertIn("station Mill (layer Zone 1 - Mill): switches 7\n", self.draw()[0])

    def test_a_side_for_a_station_no_layer_makes_stops(self):
        self.prefs(station_layers=self.RULE, station_side={"Dock": "top"})
        self.assertIn("station_side names Dock, which is not a station (stations: Mill, Quarry)", self.draw(2)[0])

    def test_a_pattern_no_layer_matches_stops(self):
        self.prefs(station_layers="Area *")
        self.assertIn("matches no layer (layers with track: Main, Zone 1 - Mill, Zone 2 - Quarry)", self.draw(2)[0])

    def test_detail_sheets_the_panel_and_build_bands_have_the_stations(self):
        self.prefs(station_layers=self.RULE)
        s = sheet.build([(str(self.tmp / "g.json"), "one")], self.tmp)
        self.assertEqual(detail.selections([o for _, _, o in s.bands]), [("Mill", ["T0"]), ("Quarry", ["T2"])])
        self.assertEqual({lb["text"] for lb in le.panel(s.bands).labels if lb["kind"] == "station"}, {"MILL", "QUARRY"})
        log = []
        bands = sheet.build_bands([(str(self.tmp / "g.json"), "one")],
                                  [dict(sheet.DEFAULTS, station_layers=self.RULE)], log)
        self.assertEqual(bands[0][2]["stations"], {"Mill": ["T0"], "Quarry": ["T2"]})
        self.assertEqual(sum("station Mill" in line for line in log), 1)


if __name__ == "__main__":
    unittest.main()

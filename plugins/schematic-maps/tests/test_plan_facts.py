"""Facts about the plan that the overrides state by place and by height: `relabel` with `places`, and `levels` whose
bands list `heights`."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

import example
import helpers
from schematic import edits, sheet
from schematic.core import SchematicError

OLD = {label: (f"T{part}", list(xy), z) for label, part, xy, _, _, z in example.SWITCHES.values()}
OLD["6"] = ("T14", [400, 306], 0)


def renumbered(graph, by=100):
    """The graph as the plan's next save gives it: the same track, every plan part number another one."""
    g = copy.deepcopy(graph)
    for d in g["nodes"].values():
        if d["kind"] != "end":
            d["label"] = f"T{int(d['label'][1:]) + by}"
    return g


def by_new_label(g):
    return {d["label"]: n for n, d in g["nodes"].items() if d["kind"] != "end"}


def relabel(g, *places, **ed):
    g = copy.deepcopy(g)
    edits.apply_edits(g, [dict(op="relabel", places=list(places), **ed)])
    return g


class Stops(unittest.TestCase):
    def stops(self, call, *texts):
        with self.assertRaises(SchematicError) as cm:
            call()
        for text in texts:
            self.assertIn(text, str(cm.exception))
        return str(cm.exception)


class Places(Stops):
    def test_a_place_finds_the_switch_whatever_its_part_number(self):
        places = [{"cm": xy, "label": label} for label, (_, xy, _) in OLD.items()]
        want = by_new_label(relabel(helpers.graph(), *places))
        self.assertEqual(set(want), set(OLD))
        self.assertEqual(want["11"], "L11")
        self.assertEqual(by_new_label(relabel(renumbered(helpers.graph()), *places)), want)

    def test_a_sheet_of_places_is_the_sheet_of_part_numbers(self):
        """The whole example, relabelled by place on a plan whose parts were numbered anew, draws the same SVG."""
        over = {k: v for k, v in example.OVERRIDES.items() if v is not None}
        over["edits"] = [{"op": "relabel", "places": [{"cm": xy, "label": label, "alias": t}
                                                      for label, (t, xy, _) in OLD.items()]}] + over["edits"][1:]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "example.plan_overrides.json").write_text(json.dumps(over))
            (Path(d) / "example.preferences.json").write_text(json.dumps(example.PREFERENCES))
            got = sheet.build([(renumbered(helpers.graph()), "example")], d).svg()
            over["edits"][0] = example.OVERRIDES["edits"][0]
            (Path(d) / "example.plan_overrides.json").write_text(json.dumps(over))
            self.assertEqual(got, sheet.build([(helpers.graph(), "example")], d).svg())

    def test_tolerance(self):
        off = {"cm": [103, 300], "label": "1"}
        said = self.stops(lambda: relabel(helpers.graph(), off), "relabel to 1 at (103, 300) cm", "within 2 cm",
                          "T10 at (100.0, 300.0) cm", "3.0 cm away", "px_per_cm")
        self.assertNotIn("T12", said)
        for g in (relabel(helpers.graph(), dict(off, within=3)), relabel(helpers.graph(), off, within=3)):
            self.assertEqual(g["nodes"]["S1"]["label"], "1")
        self.stops(lambda: relabel(helpers.graph(), dict(off, within=1), within=3), "within 1 cm")

    def test_two_junctions_in_reach_stop(self):
        self.stops(lambda: relabel(helpers.graph(), {"cm": [250, 420], "label": "12", "within": 30}),
                   "2 junctions within 30 cm", "T42", "T44", "relabel to 12")

    def test_height_tells_stacked_switches_apart(self):
        g = copy.deepcopy(helpers.graph())
        g["nodes"]["U1"]["xy"] = list(g["nodes"]["S1"]["xy"])
        place = {"cm": [100, 300], "label": "21"}
        self.stops(lambda: relabel(g, place), "T10", "T30", "height 15 cm", "`z`")
        self.assertEqual(relabel(g, dict(place, z=15))["nodes"]["U1"]["label"], "21")
        self.stops(lambda: relabel(g, dict(place, z=40)), "height 40 cm", "no junction")

    def test_the_height_tolerance_is_its_own(self):
        g, place = copy.deepcopy(helpers.graph()), {"cm": [100, 300], "label": "21", "z": 15, "within": 15}
        self.stops(lambda: relabel(g, place), "within 15 cm and 0.5 cm in height", "T10", "height 0 cm")
        g["nodes"]["U1"]["xy"] = list(g["nodes"]["S1"]["xy"])
        self.assertEqual(relabel(g, place)["nodes"]["U1"]["label"], "21")
        self.assertEqual(relabel(g, dict(place, z=15.5))["nodes"]["U1"]["label"], "21")
        self.stops(lambda: relabel(g, dict(place, z=15.6)), "no junction")

    def test_a_map_entry_and_a_place_on_one_switch_stop(self):
        self.stops(lambda: relabel(helpers.graph(), {"cm": [100, 300], "label": "1"}, map={"T10": "5"}),
                   "relabel to 1", "from T10 to 5")

    def test_one_junction_twice_stops(self):
        self.stops(lambda: relabel(helpers.graph(), {"cm": [100, 300], "label": "1"}, {"cm": [101, 300], "label": "9"}),
                   "relabel to 1", "relabel to 9", "T10")

    def test_places_are_found_before_labels_change(self):
        """New numbers may be the plan's own labels of other switches (a plan read without parts numbers them 1, 2, ..)."""
        g = copy.deepcopy(helpers.graph())
        g["nodes"]["S1"]["label"], g["nodes"]["S2"]["label"] = "1", "2"
        got = relabel(g, {"cm": [100, 300], "label": "2"}, {"cm": [260, 300], "label": "1"})
        self.assertEqual((edits.by_label(got, "2"), edits.by_label(got, "1")), ("S1", "S2"))

    def test_an_alias_is_the_one_given(self):
        got = relabel(helpers.graph(), {"cm": [100, 300], "label": "1"}, {"cm": [260, 300], "label": "2", "alias": "2A"})
        self.assertNotIn("alias", got["nodes"]["S1"])
        self.assertEqual(edits.by_label(got, "2A"), "S2")
        self.stops(lambda: edits.by_label(got, "T10"), "0 junctions answer to T10")
        self.stops(lambda: relabel(helpers.graph(), {"cm": [100, 300], "label": "1", "alias": "T12"}), "alias T12", "T12")
        self.stops(lambda: relabel(helpers.graph(), {"cm": [100, 300], "label": "T12"}, map={"T12": "2"}),
                   "T12 is also the plan part number")

    def test_beside_a_map(self):
        got = relabel(helpers.graph(), {"cm": [100, 300], "label": "1"}, map={"T12": "2"})
        self.assertEqual((got["nodes"]["S1"]["label"], got["nodes"]["S2"]["label"]), ("1", "2"))

    def test_export_of_another_size(self):
        g = copy.deepcopy(helpers.graph())
        for d in g["nodes"].values():
            d["xy"] = [c / 2 for c in d["xy"]]
        self.assertEqual(relabel(g, {"cm": [260, 300], "label": "2"}, px_per_cm=example.PX / 2)["nodes"]["S2"]["label"], "2")

    def test_bad_input_names_the_place(self):
        g, ok = helpers.graph(), {"cm": [100, 300], "label": "1"}
        for bad, text in (({"cm": [100]}, "cm must be"), ({"cm": [100, "x"]}, "cm must be"), ({"cm": [True, 1]}, "cm must be"),
                          ({"cm": [float("nan"), 1]}, "cm must be"), ({"within": 0}, "within"), ({"z": "low"}, "z must be"),
                          ({"alias": 3}, "alias must be"), ({"withn": 3}, "unknown key withn")):
            with self.subTest(bad=bad):
                self.stops(lambda: relabel(g, dict(ok, **bad)), "relabel to 1", text)
        self.stops(lambda: relabel(g, {"cm": [100, 300], "label": 1}), '"label" in quotes')
        self.stops(lambda: relabel(g), "places must be a list")
        self.stops(lambda: relabel(g, ok, map=None), "map must be an object", "None")
        self.stops(lambda: relabel(g, ok, px_per_cm=-1), "px_per_cm")
        self.stops(lambda: relabel(g, ok, tolerance=4), "unknown key tolerance")
        self.stops(lambda: edits.apply_edits(copy.deepcopy(g), [{"op": "relabel"}]), "a map", "places")


def tower(*heights):
    """Switches 1, 2, .. on one line of track, each at the height given (None: not known), with a spur each."""
    nodes, tracks = {"W": dict(kind="end", sub="bumper", label="")}, []
    before = ("W", "E")
    for i, h in enumerate(heights, 1):
        nodes[f"S{i}"] = dict(kind="switch", label=str(i), hand=1, xy=[100 * i, 0], z=h,
                              dirs={"A": [-1.0, 0.0], "B": [1.0, 0.0], "C": [0.9, 0.4]})
        nodes[f"X{i}"] = dict(kind="end", sub="bumper", label="")
        tracks += [(*before, f"S{i}", "A", 100.0 + i), (f"S{i}", "C", f"X{i}", "E", 60.0)]
        before = (f"S{i}", "B")
    nodes["E"] = dict(kind="end", sub="bumper", label="")
    tracks.append((*before, "E", "E", 100.0))
    return dict(nodes=nodes, edges=[dict(id=f"e{i}", u=u, up=up, v=v, vp=vp, cm=cm, names=[], link=False, main=False,
                                         district="", hidden=False) for i, (u, up, v, vp, cm) in enumerate(tracks)])


def bands(g, spec):
    """[(band, its switches' numbers)] as `levels` cuts the graph."""
    return [(name, sorted(d["label"] for d in sub["nodes"].values() if d["kind"] != "end"))
            for name, sub in edits.split_levels(copy.deepcopy(g), spec)]


def heights(low, high, **more):
    return dict(bands=[dict(name="Low", heights=low), dict(name="High", heights=high)], **more)


class Heights(Stops):
    def test_several_heights_are_one_band(self):
        """Heights that alternate, which one `below` a band cannot part: 0 and 20 are Low, 10 and 30 High."""
        got = bands(tower(0, 20, 10, 30), heights([0, 20], [10, 30]))
        self.assertEqual(got, [("Low", ["1", "2"]), ("High", ["3", "4"])])

    def test_ranges_and_tolerance(self):
        g = tower(0, 3.4, 12, 14.4)
        self.assertEqual(bands(g, heights([[0, 3.4]], [12, 14])), [("Low", ["1", "2"]), ("High", ["3", "4"])])
        self.stops(lambda: bands(g, heights([[0, 3.4]], [12, 14], within=0.1)),
                   "height 14.4 cm (switch 4) is in no band", "High lists height 14 cm")

    def test_the_same_cut_as_below(self):
        """The example's bands by height draw what its bands by `below` do."""
        over = {k: v for k, v in example.OVERRIDES.items() if v is not None}
        svgs = []
        for levels in (over["levels"], {"bands": [{"name": "Lower level", "heights": [0]},
                                                  {"name": "Upper level", "heights": [[14, 16]]}]}):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "example.plan_overrides.json").write_text(json.dumps(dict(over, levels=levels)))
                svgs.append(sheet.build([(helpers.graph(), "example")], d).svg())
        self.assertEqual(*svgs)

    def test_every_fault_is_named_at_once(self):
        self.stops(lambda: bands(tower(0, 7, 7, 10), heights([0, 5], [10])), "height 7 cm (switches 2, 3) is in no band",
                   "Low lists height 5 cm, where no switch is")
        self.stops(lambda: bands(tower(0, 10.4), heights([0, 10], [10.8])), "10.4 cm (switch 2) is in 2 bands, Low and High")

    def test_a_height_not_known(self):
        g = tower(0, None, 10)      # switch 2 is nearer 1 than 3, and takes its height
        self.assertEqual(bands(g, heights([0], [10])), [("Low", ["1", "2"]), ("High", ["3"])])
        self.assertEqual(bands(g, heights([0], [10], assign={"2": 10})), [("Low", ["1"]), ("High", ["2", "3"])])
        self.stops(lambda: bands(tower(None, None), heights([0], [10])), "switches 1, 2: no height known", "`assign`")

    def test_bad_input_names_the_band(self):
        g = tower(0, 10)
        for low, text in (([], "heights must be"), (5, "heights must be"), (["0"], "'0'"), ([[4, 1]], "[4, 1]"), ([True], "True"), ([10 ** 400], "a height is a number"), ([float("inf")], "inf")):
            with self.subTest(low=low):
                self.stops(lambda: bands(g, heights(low, [10])), "band Low", text)
        self.stops(lambda: bands(g, heights([0], [10], within=-1)), "within")
        self.stops(lambda: bands(g, heights([0], [10], withn=1)), "unknown key withn")
        self.stops(lambda: bands(g, {"bands": [{"name": "Low", "below": 5}, {"name": "High", "heights": [10]}]}),
                   "band Low", "some of each")
        self.stops(lambda: bands(g, {"bands": [{"heights": [0, 10]}]}), "needs a name")

    def test_below_says_which_switch_is_above_every_band(self):
        g = tower(0, 10)
        self.stops(lambda: bands(g, {"bands": [{"name": "Low", "below": 5}]}), "switch 2 at 10 cm", "not below any band")
        self.stops(lambda: bands(g, {"bands": [{"name": "Low"}]}), "band Low needs `below`", "switch 1 at 0 cm")
        self.stops(lambda: bands(g, {"bands": [{"name": "Low", "below": "5"}]}), "band Low needs `below`", "'5'")

    def test_below_files_draw_as_they_did(self):
        """A band no switch comes to may lack its `below`, and `heights` beside `below` on every band is a note."""
        low, high = {"name": "Low", "below": 5, "level": 1}, {"name": "High", "below": 99}
        self.assertEqual(bands(tower(0, 3), {"bands": [low, {"name": "High"}]}), [("Low", ["1", "2"])])
        self.assertEqual(bands(tower(0, 10), {"bands": [dict(low, heights="0 to 5"), high], "note": 1}),
                         [("Low", ["1"]), ("High", ["2"])])

    def test_a_heights_band_keeps_its_level_key(self):
        spec = {"bands": [{"name": "Low", "heights": [0], "level": 1}, {"name": "High", "heights": [10], "level": 2}]}
        self.assertEqual(bands(tower(0, 10), spec), [("Low", ["1"]), ("High", ["2"])])

    def test_bad_levels_are_named_in_both_ways(self):
        g = tower(0, 10)
        for spec in (heights([0], [10]), {"bands": [{"name": "Low", "below": 5}, {"name": "High", "below": 99}]}):
            for more, texts in (({"assign": {"2": "10"}}, ("switch 2", "'10'")), ({"assign": None}, ("assign must be",)),
                                ({"treat": [[1, 2]]}, ("treat row", "[1, 2]")), ({"treat": 3}, ("treat must be",)),
                                ({"treat": [["1", 2, 3]]}, ("treat row",)), ({"bands": ["Low"]}, ("a band needs a name", "'Low'")),
                                ({"bands": {"Low": 5}}, ("bands must be a list",))):
                with self.subTest(more=more, spec=spec):
                    self.stops(lambda: bands(g, dict(spec, **more)), *texts)

    def test_more_cuts_than_letters(self):
        self.assertEqual(len(bands(tower(*[0, 10] * 12, 0), heights([0], [10]))), 25)
        self.stops(lambda: bands(tower(*[0, 10] * 13), heights([0], [10])), "25 runs", "24 connector letters", "switches 25 and 26")


if __name__ == "__main__":
    unittest.main()

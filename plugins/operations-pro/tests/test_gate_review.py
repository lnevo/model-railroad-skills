"""Gate faults a review against the JMRI 5.16 source found, each held on a scratch copy of the showcase.

Every scenario here was also built in real JMRI 5.16 and the test states what that build did; the source
reference sits beside it. No test here starts JMRI, so the file runs anywhere.
"""
import copy as deepcopy
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "servers"))
sys.path.insert(0, str(ROOT / "tests"))

import ops_data  # noqa: E402
from ops_gates import Gates  # noqa: E402
from test_showcase_faults import Faults  # noqa: E402

FILES = {"locations": "OperationsLocationRoster.xml", "cars": "OperationsCarRoster.xml",
         "engines": "OperationsEngineRoster.xml", "routes": "OperationsRouteRoster.xml",
         "trains": "OperationsTrainRoster.xml", "setup": "Operations.xml"}


class Xml:
    """The showcase files of one copy, open for the small edits a scenario needs."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.trees = {key: ET.parse(folder / name) for key, name in FILES.items()}

    def root(self, key):
        return self.trees[key].getroot()

    def car(self, car_id):
        return self.root("cars").find(f"./cars/car[@id='{car_id}']")

    def track(self, track_id):
        return self.root("locations").find(f".//track[@id='{track_id}']")

    def stop(self, stop_id):
        return self.root("routes").find(f".//location[@id='{stop_id}']")

    def train(self, train_id):
        return self.root("trains").find(f"./trains/train[@id='{train_id}']")

    def engine(self, engine_id):
        return self.root("engines").find(f"./engines/engine[@id='{engine_id}']")

    def options(self, **values):
        self.root("setup").find(".//buildOptions").attrib.update(values)

    def add_car(self, car_id, like, **values):
        new = deepcopy.deepcopy(self.car(like))
        new.set("id", car_id)
        new.attrib.update(values)
        self.root("cars").find("./cars").append(new)
        return new

    def save(self):
        for key, name in FILES.items():
            self.trees[key].write(self.folder / name, encoding="UTF-8", xml_declaration=True)


class Review(Faults):
    def scenario(self, change) -> Path:
        folder = self.copy()
        xml = Xml(folder)
        change(xml)
        xml.save()
        return folder


class PickUps(Review):
    def test_pick_ups_off_holds_a_car_the_what_if_calls_local(self):
        """Real build: Pick ups not allowed for SWYX 1, 0 cars moved. The car has no destination, so
        Car.isLocalMove is false whatever is asked (TBC:498-500, Car:619-622)."""
        folder = self.scenario(lambda x: x.stop("11r1").set("pickups", "no"))
        out = self.why_not(folder, "SWYX 1", "Sawyer", None, "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "C6")["status"], "fail")
        self.assertFalse(out["can_move"])

    def test_an_assigned_local_destination_passes(self):
        def change(x):
            x.stop("11r1").set("pickups", "no")
            x.car("SWYX1").attrib.update(destinationId="13", secDestinationId="13s4")
        out = self.why_not(self.scenario(change), "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "C6")["status"], "pass")

    def test_a_final_destination_at_the_stop_passes(self):
        def change(x):
            x.stop("11r1").set("pickups", "no")
            x.car("SWYX1").attrib.update(nextDestId="13", nextDestTrackId="13s4")
        out = self.why_not(self.scenario(change), "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "C6")["status"], "pass")


class AssignedDestination(Review):
    """A car with an assigned destination takes checkCarForDestination, not the default search (TBC:1496-1506)."""

    @staticmethod
    def assigned(x):
        x.car("SWYX1").attrib.update(destinationId="13", secDestinationId="13s4")

    def test_drops_off_does_not_stop_a_local_move(self):
        """Real build: SWYX 1 assigned to the train, Sawyer Team to Sawyer Warehouse, with set outs off."""
        def change(x):
            self.assigned(x)
            x.stop("11r1").set("drops", "no")
        out = self.why_not(self.scenario(change), "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "D1")["status"], "pass")
        self.assertTrue(out["can_move"], out["first_failure"])

    def test_local_moves_off_stops_it(self):
        """Real build: no local moves at location (Sawyer) for car (SWYX 1), though it has no final destination."""
        def change(x):
            self.assigned(x)
            x.stop("11r1").set("localMoves", "no")
        out = self.why_not(self.scenario(change), "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "D5")["status"], "fail")
        self.assertFalse(out["can_move"])

    def test_the_default_search_keeps_its_rules(self):
        """No assigned destination: set outs off stops the car and D5 only looks at a final destination."""
        out = self.why_not(self.scenario(lambda x: x.stop("11r1").set("drops", "no")),
                           "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "D1")["status"], "fail")
        out = self.why_not(self.scenario(lambda x: x.stop("11r1").set("localMoves", "no")),
                           "SWYX 1", "Sawyer", "Sawyer Warehouse", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "D5")["status"], "pass")


class DropDirection(Review):
    def test_terminal_staging_has_no_track_direction_test(self):
        """Real build: JFN 611 delivered to East Mixed with the track West only, the train running East. tryStaging
        calls car.checkDestination and nothing else (TBC:1818-1819, TBB:2588)."""
        def change(x):
            for track in ("2s1", "2s2", "2s3", "2s4"):
                x.track(track).set("dir", "2")
        out = self.why_not(self.scenario(change), "JFN 611", "East Staging", "East Mixed", "MIXED")
        self.assertEqual(self.gate(out, "D14")["status"], "pass")
        self.assertTrue(out["can_move"], out["first_failure"])

    def test_a_switcher_ignores_the_alternate_direction_rule(self):
        """checkDropTrainDirection returns true for a local switcher before the alternate test (TBB:1620-1622)."""
        def change(x):
            x.car("SWYX1").attrib.update(nextDestId="13", nextDestTrackId="13s4")
            x.track("13s4").attrib.update(alternative="13s6", dir="1")
            x.track("13s6").set("dir", "2")
        out = self.why_not(self.scenario(change), "SWYX 1", "Sawyer", "Sawyer Yard 2", "SAWYER SWITCHER")
        self.assertEqual(self.gate(out, "D14")["status"], "pass")

    def test_a_road_train_still_needs_the_alternate_direction_rule(self):
        def change(x):
            x.car("JFN5901").attrib.update(locationId="3", secLocationId="3s1", nextDestId="9", nextDestTrackId="9s6")
            x.track("9s6").set("dir", "2")
            x.track("9s5").set("dir", "1")
        out = self.why_not(self.scenario(change), "JFN 5901", "Oakhaven", "Plant Overflow", "LOCAL-H")
        self.assertEqual(self.gate(out, "D14")["status"], "fail")


def turn_ends_at_carrow(x):
    """TURN out of West Staging with Turn A as it stands, ending at Carrow so no terminal track is in question."""
    stop = x.stop("17r3")
    stop.attrib.update(name="Carrow", locationId="3")
    x.car("HZMX9").attrib.update(locationId="3", secLocationId="3s1")


def pooled(x, order):
    """Turn A and Turn B in one pool, Turn A's cars arrived in 2026 and Turn B's one car in 2020."""
    turn_ends_at_carrow(x)
    for track in ("1s5", "1s6"):
        x.track(track).attrib.update(pool="P", order=order, minLength="0")
    for car in x.root("cars").findall("./cars/car"):
        if car.get("secLocationId") == "1s5":
            car.set("date", "06/01/2026 10:00:00")
    x.add_car("TSTX901", "TRNX1", roadNumber="901", secLocationId="1s6", date="01/01/2020 10:00:00")


class StagingPool(Review):
    def test_fifo_departs_the_track_that_filled_first(self):
        """Real build: Turn A rejected, the train departs Turn B and takes TRNX 901 (TBB:1763, 1974-2029)."""
        folder = self.scenario(lambda x: pooled(x, "FIFO"))
        gates = Gates(ops_data.load(folder))
        self.assertTrue(any("first" in p for p in gates.staging_problems(
            gates.rr.find_train("TURN"), gates.rr.find_track("Turn A"))))
        self.assertEqual(self.gate(self.why_not(folder, "TRNX 1", "Linden", None, "TURN"), "B20")["status"], "fail")
        out = self.why_not(folder, "TRNX 901", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "pass")
        self.assertEqual(self.gate(out, "B20")["status"], "pass")

    def test_lifo_departs_the_track_that_filled_last(self):
        folder = self.scenario(lambda x: pooled(x, "LIFO"))
        self.assertEqual(self.gate(self.why_not(folder, "TRNX 1", "Linden", None, "TURN"), "B20")["status"], "pass")
        self.assertEqual(self.gate(self.why_not(folder, "TRNX 901", "Linden", None, "TURN"), "B20")["status"], "fail")

    def test_mixed_dates_are_left_to_the_build(self):
        """checkStagingPool reads the first car listed, and the list order is the builder's."""
        def change(x):
            pooled(x, "FIFO")
            x.add_car("TSTX902", "TRNX1", roadNumber="902", secLocationId="1s6", date="01/01/2030 10:00:00")
        out = self.why_not(self.scenario(change), "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "not_checked")

    def test_no_pool_ignores_the_service_order(self):
        """Track.getServiceOrder answers Normal for staging outside a pool (Track:1850)."""
        def change(x):
            turn_ends_at_carrow(x)
            for track in ("1s5", "1s6"):
                x.track(track).set("order", "FIFO")
        out = self.why_not(self.scenario(change), "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "pass")


class DepartureTrack(Review):
    """The build departs the first track that passes, by moves, and only that track (TB:231-245)."""

    @staticmethod
    def two_good(x):
        turn_ends_at_carrow(x)
        x.track("1s6").set("moves", "5")
        x.add_car("TSTX901", "TRNX1", roadNumber="901", secLocationId="1s6")

    def test_the_track_with_more_moves_stays(self):
        """Real build: departs Turn A and excludes TRNX 901 (TBB:1036-1039)."""
        folder = self.scenario(self.two_good)
        out = self.why_not(folder, "TRNX 901", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "pass")
        self.assertIn("Turn A", self.gate(out, "A8")["reason"])
        self.assertNotIn("Turn B", self.gate(out, "A8")["reason"])
        self.assertEqual(self.gate(out, "B20")["status"], "fail")
        self.assertIn("Turn A", self.gate(out, "B20")["reason"])
        self.assertFalse(out["can_move"])

    def test_the_track_chosen_passes(self):
        out = self.why_not(self.scenario(self.two_good), "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "B20")["status"], "pass")
        self.assertTrue(out["can_move"], out["first_failure"])

    def test_the_second_track_is_used_when_the_first_is_refused(self):
        def change(x):
            self.two_good(x)
            x.track("1s5").set("moves", "9")
            x.track("1s6").set("moves", "0")
            x.car("TRNX1").set("type", "Observation")
            x.train("17").find("./types").remove(x.train("17").find("./types/carType[@name='Observation']"))
        folder = self.scenario(change)
        out = self.why_not(folder, "TRNX 901", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "B20")["status"], "pass")

    def test_an_auto_count_leaves_the_choice_open(self):
        """How many locomotives the train wants depends on the cars, so no track is settled before the build."""
        def change(x):
            self.two_good(x)
            x.train("17").set("numberEngines", "AUTO")
        out = self.why_not(self.scenario(change), "TRNX 901", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "not_checked")
        self.assertEqual(self.gate(out, "B20")["status"], "not_checked")


class WholeTrack(Review):
    """createCarList runs over every car on the departure track: one lost fails the build (TBB:832-906, 1056-1060)."""

    def fails_the_build(self, change):
        def both(x):
            turn_ends_at_carrow(x)
            change(x)
        folder = self.scenario(both)
        out = self.why_not(folder, "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "fail", self.gate(out, "A8")["reason"])
        self.assertEqual(self.gate(out, "B20")["status"], "fail")
        self.assertFalse(out["can_move"])
        gates = Gates(ops_data.load(folder))
        self.assertIn("A8", [g["gate"] for g in gates.build_blockers(gates.rr.find_train("TURN"))])
        return folder

    def test_an_out_of_service_car(self):
        """Real build failed: buildErrorLocationOutOfService."""
        self.fails_the_build(lambda x: x.car("TRNX2").set("outOfService", "true"))

    def test_a_car_of_unknown_location(self):
        self.fails_the_build(lambda x: x.car("TRNX2").set("locUnknown", "true"))

    def test_a_caboose_of_an_excluded_road(self):
        """Real build failed: buildErrorNotAllCars, after TBB:906 removes JFN 777."""
        def change(x):
            x.add_car("TSTC777", "JFN1301", roadNumber="777", locationId="1", secLocationId="1s5")
            x.train("17").set("cabooseRoadOption", "Exclude")
            ET.SubElement(ET.SubElement(x.train("17"), "cabooseRoads"), "carRoad", name="JFN")
        self.fails_the_build(change)

    def test_a_fred_car_bound_short_of_the_terminal(self):
        """Real build failed: a FRED car with a destination that is not the terminal is removed (TBB:870)."""
        self.fails_the_build(lambda x: x.add_car("TSTF777", "TRNX1", roadNumber="777", fred="true",
                                                 destinationId="7", secDestinationId="7s2"))

    def test_a_non_lead_kernel_car_of_an_excluded_road(self):
        """Real build failed: A8 skips non-lead kernel cars, createCarList does not."""
        def change(x):
            x.train("17").set("carRoadOption", "Exclude")
            ET.SubElement(ET.SubElement(x.train("17"), "carRoads"), "carRoad", name="ZZZ")
            x.car("HZMX12").set("roadName", "ZZZ")
        self.fails_the_build(change)

    def test_on_time_mode_loses_only_that_car(self):
        """TBB:1056: a removal fails the build only when on-time mode is off."""
        def change(x):
            turn_ends_at_carrow(x)
            x.options(onTime="true")
            x.train("17").set("carRoadOption", "Exclude")
            ET.SubElement(ET.SubElement(x.train("17"), "carRoads"), "carRoad", name="ZZZ")
            x.car("HZMX12").set("roadName", "ZZZ")
        out = self.why_not(self.scenario(change), "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "pass")
        self.assertEqual(self.gate(out, "B20")["status"], "pass")

    def test_on_time_mode_still_fails_on_an_out_of_service_car(self):
        """buildErrorLocationOutOfService is thrown whatever the mode (TBB:843-850)."""
        def change(x):
            turn_ends_at_carrow(x)
            x.options(onTime="true")
            x.car("TRNX2").set("outOfService", "true")
        out = self.why_not(self.scenario(change), "TRNX 1", "Linden", None, "TURN")
        self.assertEqual(self.gate(out, "A8")["status"], "fail")


class Locomotives(Review):
    @staticmethod
    def one_engine(x):
        x.train("1").set("numberEngines", "1")
        x.engine("JFN55").attrib.update(locationId="1", secLocationId="1s1")

    def no_diesel(self, x, location="3"):
        for track in x.root("locations").find(f"./locations/location[@id='{location}']").findall("track"):
            for kind in track.find("types").findall("locoType"):
                track.find("types").remove(kind)

    def test_a_terminal_that_refuses_the_locomotive_is_not_a_pass(self):
        """Real build failed: every Carrow track refused JFN 55 on type, so getEngines left West Custom unused
        and no staging track remained (TBE:818-866, TB:241-247). The port leaves that to the build."""
        def change(x):
            self.one_engine(x)
            self.no_diesel(x)
        out = self.why_not(self.scenario(change), "JFN 601", "Carrow", None, "CUSTOM")
        self.assertEqual(self.gate(out, "A8")["status"], "not_checked")
        self.assertIn("Carrow", self.gate(out, "A8")["reason"])
        self.assertEqual(self.gate(out, "B20")["status"], "not_checked")

    def test_a_terminal_that_takes_it_stays_a_pass(self):
        out = self.why_not(self.scenario(self.one_engine), "JFN 601", "Carrow", None, "CUSTOM")
        self.assertEqual(self.gate(out, "A8")["status"], "pass")


class TerminalTrack(Review):
    @staticmethod
    def returning(x):
        x.options(aggressive="true", stagingTrackAvail="true")
        x.add_car("TSTX777", "TRNX1", roadNumber="777", locationId="7", secLocationId="7s2", load="E")

    def test_a_returning_train_ends_on_its_departure_track(self):
        """Real build: TRNX 777 assigned to Turn A, occupied at the start (TB:165-167, TBB:137-141)."""
        out = self.why_not(self.scenario(self.returning), "TRNX 777", "West Staging", "Turn A", "TURN")
        self.assertEqual(self.gate(out, "D12")["status"], "pass", self.gate(out, "D12")["reason"])
        self.assertTrue(out["can_move"], out["first_failure"])

    def test_not_on_the_other_track(self):
        out = self.why_not(self.scenario(self.returning), "TRNX 777", "West Staging", "Turn B", "TURN")
        self.assertEqual(self.gate(out, "D12")["status"], "fail")
        self.assertIn("Turn A", self.gate(out, "D12")["reason"])

    def test_only_the_first_accepted_track_is_offered(self):
        """Real build: East Swap, the fewest moves of the two that pass, is the track at East Staging (TB:170-176)."""
        def change(x):
            x.track("2s1").set("moves", "9")
            x.track("2s2").set("dropOption", "Any")
        folder = self.scenario(change)
        gates = Gates(ops_data.load(folder))
        train = gates.rr.find_train("MIXED")
        self.assertEqual(gates.terminal_choice(train)[0].name, "East Swap",
                         [(t.name, gates.terminal_track_problems(train, t)) for t in gates.rr.find_location("East Staging").tracks])
        self.assertEqual(self.gate(self.why_not(folder, "JFN 611", "East Staging", "East Mixed", "MIXED"), "D12")["status"],
                         "fail")
        self.assertEqual(self.gate(self.why_not(folder, "JFN 611", "East Staging", "East Swap", "MIXED"), "D12")["status"],
                         "pass")


class ManualLines(Review):
    """manualBuild runs before removeCaboosesAndCarsWithFred (TB:104-106), so a line can place what the train
    does not need."""

    @staticmethod
    def caboose_line(count):
        def change(x):
            track = x.track("3s4")
            track.set("pickupOption", "Any")
            for child in track.findall("pickupIds"):
                track.remove(child)
            build = ET.SubElement(x.root("trains").find("manualBuilds"), "manualBuild", id="9", trainId="6",
                                  name="LOCAL-B", comment="")
            ET.SubElement(build, "mbItem", id="9m1", sequenceId="1", trainScheduleId="", type="Caboose", road="",
                          load="", count=str(count), warn="false", fail="false", remove="false")
        return change

    def test_one_line_for_two_cabooses_leaves_the_choice_to_the_build(self):
        """Real build: LOCAL-B took JFN 1302 and left JFN 1301, on a line asking for one."""
        folder = self.scenario(self.caboose_line(1))
        for car in ("JFN 1301", "JFN 1302"):
            out = self.why_not(folder, car, "Brae", None, "LOCAL-B")
            self.assertEqual(self.gate(out, "B17")["status"], "not_checked", car)

    def test_a_line_for_each_caboose_passes(self):
        out = self.why_not(self.scenario(self.caboose_line(2)), "JFN 1301", "Brae", None, "LOCAL-B")
        self.assertEqual(self.gate(out, "B17")["status"], "pass")
        self.assertIn("B19", self.gate(out, "B17")["reason"])

    def test_no_line_keeps_the_failure(self):
        out = self.why_not(self.copy(), "JFN 1301", "Brae", None, "LOCAL-B")
        self.assertEqual(self.gate(out, "B17")["status"], "fail")

    def test_a_fred_car_the_train_does_not_need_is_gone_already(self):
        """createCarList removes it before manualBuild runs, so no line can save it (TBB:952-957)."""
        def change(x):
            self.caboose_line(1)(x)
            line = x.root("trains").find("./manualBuilds/manualBuild[@id='9']/mbItem")
            line.set("type", "Boxcar")
            x.car("JFN601").attrib.update(fred="true", locationId="3", secLocationId="3s1")
        out = self.why_not(self.scenario(change), "JFN 601", "Brae", None, "LOCAL-B")
        self.assertEqual(self.gate(out, "B17")["status"], "fail")


class RoadAndLoadType(unittest.TestCase):
    """Track.isRoadNameAndLoadTypeAccepted, JMRI 5.18: a road list entry can name one load type."""

    def test_an_entry_for_empties_refuses_the_load(self):
        for option, load_type, answer in (("Include", "Empty", True), ("Include", "Load", False), ("Include", None, True),
                                          ("Exclude", "Empty", False), ("Exclude", "Load", True), ("Exclude", None, True)):
            track = ops_data.Track(id="1s1", name="Spur", type="Spur", location_id="1", road_option=option, roads=["CSX & Empty"])
            self.assertEqual(track.accepts_road("CSX", load_type), answer, (option, load_type))
        self.assertFalse(ops_data.Track(id="1s1", name="Spur", type="Spur", location_id="1", road_option="Include",
                                        roads=["CSX & Empty"]).accepts_road("NS", "Empty"))


if __name__ == "__main__":
    unittest.main()

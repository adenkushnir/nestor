# Tests for trips on the wall: the Trips list's rows, the whole-trip card, the Next card's ticket and trip chip, the
# evening pop-up, flight change alerts, Datebook's Show on wall and John's show_trip
# (run with: .venv/Scripts/python -m unittest discover tests)
import datetime
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import john_tools
from nestor import trip_watch
from nestor import wall
from nestor import wall_live
NOW = datetime.datetime(2026, 12, 19, 20, 15)

# A Chicago trip: a flight out on its calendar event (with train and leave time), a hotel and a flight home
def chicago():
    return {"id": 31, "title": "Chicago", "start": "2026-12-20", "end": "2026-12-23", "plans": [
        {"id": 31, "title": "Flight UA1525 to Chicago", "start": "2026-12-20T07:05", "end": "", "place": "Newark",
         "confirmation": "K7QX2M", "kind": "flight", "flight": "UA1525", "from_code": "EWR", "to_code": "ORD",
         "to_city": "Chicago", "event_id": 90, "travel": "", "deliberate": False},
        {"id": 32, "title": "River North hotel", "start": "2026-12-20T15:00", "end": "2026-12-23T11:00",
         "place": "Chicago", "confirmation": "88213504", "kind": "hotel", "flight": "", "from_code": "", "to_code": "",
         "to_city": "", "event_id": 0, "travel": "", "deliberate": False},
        {"id": 33, "title": "Flight UA2178 to Newark", "start": "2026-12-23T18:10", "end": "", "place": "O'Hare",
         "confirmation": "K7QX2M", "kind": "flight", "flight": "UA2178", "from_code": "ORD", "to_code": "EWR",
         "to_city": "Newark", "event_id": 0, "travel": "", "deliberate": False}]}

# The flight out's calendar event, as Datebook sends it
def flight_event(gate="C71", delay=0, text="On time · departs 7:05 AM · Terminal C"):
    return {"id": "90-1797760", "title": "Flight UA1525 to Chicago", "start": "2026-12-20T07:05",
            "end": "2026-12-20T08:37", "all_day": False, "place": "Newark", "leave_by": "2026-12-20T05:02",
            "travel": "NJ Transit train", "early": 60,
            "train": {"departs": "05:14", "from": "New Brunswick", "to": "Newark Airport", "id": "3806",
                      "arrives": "05:41", "track": "1", "late": 0, "status": "On time"},
            "flight": {"text": text, "late": delay >= 5, "number": "UA1525", "to_city": "Chicago", "to_code": "ORD",
                       "from_code": "EWR", "delay": delay, "departs": "2026-12-20T07:05",
                       "lands": "2026-12-20T08:37", "terminal": "C", "gate": gate}}

# The Trips list and the trip card
class TripCardTests(unittest.TestCase):
    # A trip's row: dates, how far off, a pill per booking, nights, and the leave line once it's close
    def test_trip_row(self):
        row = wall.trip_row(chicago(), [flight_event()], NOW)
        self.assertEqual(row["under"], "Sun Dec 20 – Wed Dec 23")
        self.assertEqual(row["when"], "Tomorrow")
        self.assertEqual(row["trip"], "31")
        self.assertEqual(row["nights"], "3 nights")
        self.assertEqual(row["bookings"][0], {"kind": "flight", "text": "UA1525 · Sun 7:05 AM"})
        self.assertEqual(row["bookings"][1], {"kind": "hotel", "text": "River North hotel"})
        self.assertEqual(row["next"], "Leave 5:02 AM · NJ Transit train")
        far = wall.trip_row(chicago(), [flight_event()], NOW - datetime.timedelta(days=10))
        self.assertEqual(far["next"], "")  # not close yet

    # The Lists screen's Trips column uses the trip rows
    def test_lists_column(self):
        screen = wall.lists_screen({"trips": [chicago()]}, NOW, {"events": [flight_event()]})
        column = next(column for column in screen["columns"] if column["key"] == "trips")
        self.assertEqual(column["rows"][0]["trip"], "31")
        self.assertEqual(column["rows"][0]["value"], "")

    # The whole trip: every day's steps, the flight's own steps from its calendar event, the hotel in and out, the
    # codes once each, and the next step lit
    def test_whole_trip(self):
        card = wall.whole_trip(chicago(), [flight_event()], [], NOW)
        self.assertEqual(card["title"], "Chicago")
        self.assertEqual(card["away"], "Tomorrow")
        self.assertEqual([day["day"] for day in card["days"]], ["Sun Dec 20 · tomorrow", "Wed Dec 23"])
        first_day = card["days"][0]["steps"]
        self.assertEqual(first_day[0]["lit"], "lit")
        self.assertIn("Check in", [step["title"] for step in first_day])
        last_day = [step["title"] for step in card["days"][1]["steps"]]
        self.assertEqual(last_day, ["Check out", "UA2178 to Newark"])
        self.assertEqual(card["codes"], ["UA1525 K7QX2M", "River North 88213504"])
        self.assertEqual(card["leave"], "Leave 5:02 AM · NJ Transit train")
        self.assertEqual(card["status"], {"text": "UA1525 · On time · Gate C71", "late": False})

    # During the trip the card says which day it is, and done plans fade
    def test_during_trip(self):
        card = wall.whole_trip(chicago(), [flight_event()], [], datetime.datetime(2026, 12, 21, 12, 0))
        self.assertEqual(card["away"], "Day 2 of 4")
        self.assertTrue(card["days"][0]["steps"][0]["past"])
        self.assertEqual(card["days"][1]["steps"][0].get("lit"), "lit")

    # A gate change shows on the pill in orange
    def test_gate_change(self):
        event = flight_event(gate="C74")
        pill = wall.flight_pill(event, {"UA1525|2026-12-20": {"gate_was": "C71"}})
        self.assertEqual(pill, {"text": "UA1525 · Gate C71 → C74", "late": True})

# The Next card on a trip day
class TicketTests(unittest.TestCase):
    # A flight that's part of a trip: the ticket, the trip's chip and its id (a tap opens the whole trip)
    def test_flight_ticket(self):
        now = datetime.datetime(2026, 12, 20, 4, 30)
        card = wall.trip_next_card(flight_event(), [chicago()], now, [])
        self.assertEqual(card["trip_id"], "31")
        self.assertEqual(card["chip"], "Chicago trip · day 1 of 4")
        ticket = card["ticket"]
        self.assertEqual((ticket["from"], ticket["departs"], ticket["to"], ticket["lands"]),
                         ("EWR", "7:05 AM", "ORD", "8:37 AM"))
        self.assertEqual(ticket["pills"][0]["text"], "UA1525 · On time · Gate C71")
        self.assertEqual(ticket["pills"][1]["text"], "5:14 train")  # not on the (empty) board yet

    # A train ride shows its stations; an event that's neither keeps the usual card, without a chip off a trip
    def test_train_and_plain(self):
        ride = {"title": "Weekend in Boston", "start": "2026-12-20T16:00", "train": {
            "departs": "12:58", "from": "New Brunswick Station", "to": "Boston South Station", "arrives": "16:00"}}
        ticket = wall.ticket(ride, [])
        self.assertEqual((ticket["from"], ticket["to"], ticket["kind"]), ("New Brunswick", "Boston South", "train"))
        plain = wall.trip_next_card({"title": "Dinner", "start": "2026-12-20T19:00"}, [chicago()],
                                    datetime.datetime(2026, 12, 20, 12, 0), [])
        self.assertIsNone(plain["ticket"])
        self.assertNotIn("chip", plain)

# The trip watch: the evening pop-up and flight changes
class TripWatchTests(unittest.TestCase):
    # A fresh watch file, and Datebook's state as given
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path_patch = mock.patch("nestor.trip_watch.WATCH_PATH", os.path.join(folder.name, "trip_watch.json"))
        path_patch.start()
        self.addCleanup(path_patch.stop)
        self.events = [flight_event()]
        state_patch = mock.patch("nestor.datebook.read_state", lambda now=None: {
            "lists": {"trips": [chicago()]}, "events": self.events})
        state_patch.start()
        self.addCleanup(state_patch.stop)
        self.alerts = []
        self.chimes = []
        self.quiet = False
        self.announcer = SimpleNamespace(alert=lambda text, source, key=None: self.alerts.append(text),
                                         quiet_hours=SimpleNamespace(is_quiet=lambda now=None: self.quiet))

    # One round at a time
    def run_round(self, now):
        with mock.patch("nestor.wall_live.show") as show:
            did = trip_watch.watch_round(self.announcer, lambda: self.chimes.append(1), now)
        return did, show

    # The evening before, the trip's card pops up once with a chime; not at other hours or in quiet hours
    def test_evening_pop_up(self):
        did, show = self.run_round(datetime.datetime(2026, 12, 19, 19, 30))
        show.assert_not_called()
        did, show = self.run_round(NOW)
        show.assert_called_once_with("tripcard", {"id": "31"})
        self.assertEqual(self.chimes, [1])
        did, show = self.run_round(NOW + datetime.timedelta(minutes=5))
        show.assert_not_called()

    # Quiet hours keep it down
    def test_quiet_evening(self):
        self.quiet = True
        did, show = self.run_round(NOW)
        show.assert_not_called()

    # A flight is noted first, then a gate change and a delay are each said once, and the wall shows the old gate
    def test_flight_changes(self):
        early = datetime.datetime(2026, 12, 19, 18, 0)
        self.run_round(early)
        self.assertEqual(self.alerts, [])
        self.events = [flight_event(gate="C74")]
        self.run_round(early + datetime.timedelta(minutes=1))
        self.assertEqual(self.alerts, ["Heads up: UA1525 moved to gate C74."])
        self.assertEqual(trip_watch.changes(), {"UA1525|2026-12-20": {"gate_was": "C71"}})
        self.events = [flight_event(gate="C74", delay=40, text="Delayed 40 min · departs 7:45 AM")]
        self.events[0]["flight"]["departs"] = "2026-12-20T07:45"
        self.run_round(early + datetime.timedelta(minutes=2))
        self.assertEqual(self.alerts[-1], "Heads up: UA1525 is delayed 40 minutes; it now leaves at 7:45.")
        self.run_round(early + datetime.timedelta(minutes=3))
        self.assertEqual(len(self.alerts), 2)  # nothing new, nothing said

# Datebook's Show on wall and John's show_trip
class OpenTripTests(unittest.TestCase):
    # Datebook's state has the trip
    def setUp(self):
        state_patch = mock.patch("nestor.datebook.read_state", lambda now=None: {
            "lists": {"trips": [chicago()]}, "events": [flight_event()]})
        state_patch.start()
        self.addCleanup(state_patch.stop)

    # John opens a trip by its name, or the next one; an unknown name says which trips there are
    def test_show_trip(self):
        tools = john_tools.JohnTools.__new__(john_tools.JohnTools)
        with mock.patch("nestor.wall_live.show") as show:
            found = tools.show_trip("my Chicago trip")
            show.assert_called_once_with("tripcard", {"id": "31"})
        self.assertEqual(found["shown"], "Chicago")
        self.assertIn("Sun Dec 20", found["days"][0])
        with mock.patch("nestor.wall_live.show"):
            self.assertEqual(tools.show_trip("")["shown"], "Chicago")
            missing = tools.show_trip("Tokyo")
        self.assertEqual(missing["trips"], ["Chicago"])

    # The trip card view can be shown with its data
    def test_view_allowed(self):
        with mock.patch("nestor.wall_live.poke"):
            shown = wall_live.show("tripcard", {"id": "31"})
        self.assertEqual(shown["view"], "tripcard")
        self.assertEqual(shown["data"], {"id": "31"})

if __name__ == "__main__":
    unittest.main()

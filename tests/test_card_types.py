# Tests for John's card types: asking only for missing answers, a bad answer, silence, taps, timers sharing the one
# Timer card, quick picks, the Custom card's fixed name, and moving the old named cards over
# (run with: .venv/Scripts/python -m unittest discover tests)
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock
from nestor import card_types
from nestor import john_tools
from nestor import timers
from nestor import wall_cards
NOW = datetime.datetime(2026, 12, 16, 17, 30)
STOPS = {"the yard": "The Yard (Scott Hall)", "student center": "Student Center"}
ROUTES = {"The Yard (Scott Hall)": ["A", "EE", "LX"], "Student Center": ["A", "B"]}

# A stop's full name for what was said ("" for none), like the bus timetable's
def fake_stop_name(words):
    return STOPS.get(str(words).lower().replace(" (scott hall)", ""), "")

# The routes at a stop, like the bus timetable's
def fake_routes_at(words):
    return ROUTES.get(fake_stop_name(words) or words, [])

# The next buses at a stop: one LX and one A, both live
def fake_next_buses(stop, route="", now=None, count=3):
    now = now or NOW
    buses = [{"route": "LX", "toward": "College Ave", "expected": now + datetime.timedelta(minutes=4), "live": True,
              "minutes_late": 2, "trip": "t1", "stop_index": 5, "color": "E8364F"},
             {"route": "A", "toward": "Busch", "expected": now + datetime.timedelta(minutes=9), "live": True,
              "minutes_late": 0, "trip": "t2", "stop_index": 3, "color": ""}]
    return {"stop": fake_stop_name(stop) or stop, "buses": [bus for bus in buses if not route or bus["route"] == route]}

# Each test gets its own card, timer and old-card files, the bus timetable faked, and nothing asking
class CardTypesTestCase(unittest.TestCase):
    # Fresh files and a clean slate
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        patches = [mock.patch("nestor.card_types.STATE_PATH", os.path.join(folder.name, "card_types.json")),
                   mock.patch("nestor.card_types.OLD_CARDS_BACKUP", os.path.join(folder.name, "backup.json")),
                   mock.patch("nestor.timers.TIMERS_PATH", os.path.join(folder.name, "timers.json")),
                   mock.patch("nestor.timers.STATE_PATH", os.path.join(folder.name, "timers_state.json")),
                   mock.patch("nestor.wall_cards.CARDS_PATH", os.path.join(folder.name, "wall_cards.json")),
                   mock.patch("nestor.timers.scheduler", None),
                   mock.patch("nestor.card_types.asking", None),
                   mock.patch("nestor.card_types.tap_result", None),
                   mock.patch("nestor.card_types.seen_timers", set()),
                   mock.patch("nestor.card_types.timers_known", False),
                   mock.patch("nestor.card_types.fills", {}),
                   mock.patch("nestor.card_types.tap_listeners", []),
                   mock.patch("nestor.card_types.home_spot", lambda: None),
                   mock.patch("nestor.campus_buses.stop_name", fake_stop_name),
                   mock.patch("nestor.campus_buses.routes_at", fake_routes_at),
                   mock.patch("nestor.campus_buses.next_buses", fake_next_buses),
                   mock.patch("nestor.campus_buses.bus_positions", lambda: {}),
                   mock.patch("nestor.campus_buses.read_timetable", lambda: None)]

        # Each patch, undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        card_types.tapped.clear()
        card_types.wants_john.clear()

    # The cards up now, by type
    def up(self, now=NOW):
        return {card["type"]: card for card in card_types.up_cards(now)}

# John asks only for what's missing, one question at a time, and a filled card goes up
class AskingTests(CardTypesTestCase):
    # "Set a timer" asks how long; "30 seconds" fills the card named Timer
    def test_set_a_timer_asks_then_fills(self):
        reply = card_types.request("timer", {}, now=NOW)
        self.assertEqual(reply["ask"], "How long, boss?")
        self.assertEqual(len(reply["choices"]), 4)
        self.assertEqual(card_types.asking["key"], "length")
        made = card_types.request("timer", {"length": "30 seconds"}, now=NOW)
        self.assertEqual(made["made"], "Timer")
        self.assertIsNone(card_types.asking)
        card = self.up()["timer"]
        self.assertEqual(card["name"], "Timer")
        self.assertEqual(card["data"]["items"][0]["total"], 30)
        self.assertEqual(card["data"]["items"][0]["label"], "30 seconds")

    # "Set a 10 minute pasta timer" asks nothing
    def test_full_timer_asks_nothing(self):
        made = card_types.request("timer", {"length": "10 minutes", "label": "pasta"}, now=NOW)
        self.assertEqual(made["made"], "Timer")
        self.assertEqual(self.up()["timer"]["data"]["items"][0]["label"], "Pasta")

    # "Show me the buses" asks the stop, then the route (routes that call there, soonest first, and Any route)
    def test_buses_ask_stop_then_route(self):
        self.assertEqual(card_types.request("buses", {}, now=NOW)["ask"], "Which stop, boss?")
        reply = card_types.request("buses", {"stop": "the yard"}, now=NOW)
        self.assertEqual(reply["ask"], "Which route?")
        self.assertEqual(reply["choices"][:2], ["LX", "A"])
        self.assertEqual(reply["choices"][-1], "Any route")
        made = card_types.request("buses", {"route": "lx"}, now=NOW)
        self.assertEqual(made["made"], "Buses")
        card = self.up()["buses"]
        self.assertEqual(card["answers"], {"stop": "The Yard (Scott Hall)", "route": "LX"})
        self.assertEqual(card["data"]["buses"][0]["late"], 2)
        self.assertIsNone(card["data"]["buses"][0]["away"])  # no live position: the card hides that bus

    # A stop said with the question skips straight to the route; a bad answer gets one sentence, then the question
    def test_bad_answer_is_said_then_asked_again(self):
        reply = card_types.request("buses", {"stop": "the moon"}, now=NOW)
        self.assertEqual(reply["ask"], "There's no stop called the moon. Which stop, boss?")
        reply = card_types.request("buses", {"stop": "the yard", "route": "zz"}, now=NOW)
        self.assertEqual(reply["ask"], "The ZZ doesn't stop at The Yard (Scott Hall). Which route?")
        reply = card_types.request("timer", {"length": "banana"}, now=NOW)
        self.assertEqual(reply["ask"], "I didn't get how long banana is. How long, boss?")

    # Cards that ask nothing go straight up
    def test_cards_that_ask_nothing(self):
        with mock.patch("nestor.card_types.fill", lambda kind, answers, now: {"ok": True}):
            # Each type that asks nothing
            for kind in ("trains", "weather", "package", "trip"):
                self.assertEqual(card_types.request(kind, {}, now=NOW)["made"], card_types.TYPES[kind]["name"])
        self.assertEqual(set(self.up()), {"trains", "weather", "package", "trip"})

    # Asking for a type that's already up replaces what it shows
    def test_asking_again_replaces(self):
        card_types.request("buses", {"stop": "the yard", "route": "lx"}, now=NOW)
        card_types.request("buses", {"stop": "student center", "route": "b"}, now=NOW)
        self.assertEqual(self.up()["buses"]["answers"]["stop"], "Student Center")
        self.assertEqual(len([card for card in card_types.up_cards(NOW) if card["type"] == "buses"]), 1)

    # Scores asks the league only when the team plays in more than one
    def test_scores_league_only_when_ambiguous(self):
        with mock.patch("nestor.card_types.team_leagues", lambda team: ["ncaab", "ncaaf"]):
            reply = card_types.request("scores", {"team": "Rutgers"}, now=NOW)
        self.assertEqual(reply["ask"], "Which one, boss?")
        self.assertEqual(reply["choices"], ["College basketball", "College football"])
        with mock.patch("nestor.card_types.team_leagues", lambda team: ["nba"]):
            self.assertEqual(card_types.check("scores", {"team": "Knicks"}, NOW)[0]["league"], "nba")

    # Countdown works the date out when it can, and asks for it when nothing knows
    def test_countdown_date(self):
        self.assertEqual(card_types.check("countdown", {"what": "New Year's Eve"}, NOW)[0]["date"], "2026-12-31")
        with mock.patch("nestor.card_types.find_date", lambda words, now: None):
            self.assertEqual(card_types.request("countdown", {"what": "my party"}, now=NOW)["ask"],
                             "What date is that, boss?")
            self.assertEqual(card_types.check("countdown", {"what": "my party", "date": "jan 9"}, NOW)[0]["date"],
                             "2027-01-09")

    # Only the 13 types exist: John can't make up a card or its name
    def test_no_made_up_cards(self):
        self.assertEqual(len(card_types.TYPES), 13)
        with self.assertRaises(ValueError):
            card_types.request("rutgers basketball", {}, now=NOW)
        names = [definition["name"] for definition in card_types.TYPES.values()]
        self.assertIn("Custom", names)

# Silence gets one repeat, then the card closes and nothing is made
class SilenceTests(CardTypesTestCase):
    # The question once more, then nothing
    def test_one_repeat_then_close(self):
        card_types.request("timer", {}, now=NOW)
        self.assertEqual(card_types.silence(), "How long, boss?")
        self.assertEqual(card_types.silence(), "")
        self.assertIsNone(card_types.asking)
        self.assertEqual(timers.read_items(), [])

    # A new question gets its own repeat
    def test_new_question_new_repeat(self):
        card_types.request("buses", {}, now=NOW)
        card_types.silence()
        card_types.request("buses", {"stop": "the yard"}, now=NOW)
        self.assertEqual(card_types.silence(), "Which route?")

# A tap and a spoken answer do the same thing; a tap cuts John off
class TapTests(CardTypesTestCase):
    # A tapped choice answers the question, tells John, and keeps what it did for him to say
    def test_tap_answers(self):
        heard = []
        card_types.tap_listeners.append(lambda: heard.append(True))
        card_types.request("timer", {}, now=NOW)
        done = card_types.answer_tap("5 min", now=NOW)
        self.assertEqual(done["made"], "Timer")
        self.assertTrue(card_types.tapped.is_set())
        self.assertEqual(heard, [True])
        self.assertEqual(card_types.tap_result["made"], "Timer")

    # A spoken choice ("LX") fills it in without asking Claude; other words go to Claude
    def test_spoken_choice(self):
        card_types.request("buses", {"stop": "the yard"}, now=NOW)
        self.assertIsNone(card_types.answer_words("what's the weather", now=NOW))
        self.assertEqual(card_types.answer_words("LX.", now=NOW)["made"], "Buses")
        self.assertFalse(card_types.tapped.is_set())

    # A tile that asks makes John say its question out loud; Cancel closes it with nothing made
    def test_tile_and_cancel(self):
        reply = card_types.tile("clock", now=NOW)
        self.assertEqual(reply["ask"], "Which city, boss?")
        self.assertTrue(card_types.wants_john.is_set())
        card_types.cancel_asking()
        self.assertIsNone(card_types.asking)
        self.assertNotIn("clock", self.up())

    # The asking screen shows the blank card with the answers so far, the question, choices and quick picks
    def test_asking_screen(self):
        state = card_types.read_state()
        card_types.add_pick(state, "buses", "LX at the Yard", {"stop": "The Yard", "route": "LX"})
        card_types.write_state(state)
        card_types.request("buses", {"stop": "the yard"}, now=NOW)
        shown = card_types.wall_state(NOW)["asking"]
        self.assertEqual(shown["name"], "Buses")
        self.assertEqual(shown["answers"]["stop"], "The Yard")
        self.assertEqual(shown["picks"][0]["name"], "LX at the Yard")
        self.assertEqual(len(card_types.wall_state(NOW)["types"]), 13)

# Timers share the one Timer card; each stops by itself, and the card goes blank when the last ends
class TimerCardTests(CardTypesTestCase):
    # Two timers join one card, soonest first; three show all three (the wall draws two and "+1 more")
    def test_timers_join_one_card(self):
        card_types.request("timer", {"length": "10 minutes", "label": "pasta"}, now=NOW)
        card_types.request("timer", {"length": "5 minutes"}, now=NOW)
        items = self.up()["timer"]["data"]["items"]
        self.assertEqual([item["label"] for item in items], ["5 min", "Pasta"])
        card_types.request("timer", {"length": "1 hour"}, now=NOW)
        self.assertEqual(len(self.up()["timer"]["data"]["items"]), 3)
        self.assertEqual(len(card_types.up_cards(NOW)), 1)

    # Stopping one leaves the others; when the last ends the card goes blank
    def test_stop_one_then_blank(self):
        first = card_types.request("timer", {"length": "1 minute"}, now=NOW)
        card_types.request("timer", {"length": "20 minutes"}, now=NOW)
        card_types.stop_item(first["id"])
        self.assertEqual(len(self.up()["timer"]["data"]["items"]), 1)
        self.assertNotIn("timer", self.up(NOW + datetime.timedelta(minutes=21)))
        self.assertNotIn("timer", card_types.read_state()["up"])

    # Close only hides the card (the timer goes on); a new timer opens it again
    def test_close_hides_new_timer_reopens(self):
        card_types.request("timer", {"length": "10 minutes"}, now=NOW)
        self.up()
        card_types.close("timer", NOW)
        self.assertNotIn("timer", self.up())
        self.assertEqual(len(timers.read_items()), 1)
        timers.add_timer(120, "", NOW)
        self.assertEqual(len(self.up()["timer"]["data"]["items"]), 2)

    # set_timer by John fills the Timer card too
    def test_set_timer_tool_fills_the_card(self):
        tools = john_tools.JohnTools.__new__(john_tools.JohnTools)
        json.loads(tools.call("set_timer", {"minutes": 3, "label": ""}))
        self.assertEqual(self.up(datetime.datetime.now())["timer"]["data"]["items"][0]["label"], "3 min")

# Quick picks: saved with the star or by voice, one tap to fill the card, renamed or deleted
class PickTests(CardTypesTestCase):
    # A pick skips every question
    def test_pick_skips_questions(self):
        card_types.request("buses", {"stop": "the yard", "route": "lx"}, now=NOW)
        pick = card_types.save_pick("buses", now=NOW)
        self.assertEqual(pick["name"], "LX at The Yard")
        card_types.close("buses", NOW)
        self.assertEqual(card_types.use_pick(pick["id"], now=NOW)["made"], "Buses")
        self.assertIn("buses", self.up())

    # Renamed, then deleted
    def test_rename_and_delete(self):
        card_types.request("timer", {"length": "30 seconds"}, now=NOW)
        pick = card_types.save_pick("timer", now=NOW)
        self.assertEqual(pick["name"], "30 seconds")
        card_types.change_pick(pick["id"], "rename", "Eggs")
        self.assertEqual(card_types.find_pick("eggs")[1]["answers"], {"length": "30"})
        card_types.change_pick("Eggs", "delete")
        self.assertIsNone(card_types.find_pick("eggs"))

    # John's cards tool asks through the code, and a pick by name skips the questions
    def test_john_cards_tool(self):
        tools = john_tools.JohnTools.__new__(john_tools.JohnTools)
        reply = json.loads(tools.call("cards", {"action": "show", "type": "buses", "answers": {}, "spec": "",
                                                "name": "", "value": ""}))
        self.assertEqual(reply["ask"], "Which stop, boss?")

# The Custom card always has its fixed name
class CustomTests(CardTypesTestCase):
    # Whatever name the spec gives, it's Custom
    def test_custom_is_named_custom(self):
        spec = {"name": "Fencing club members", "size": "medium", "slot": "trains",
                "pieces": [{"type": "big", "text": "55", "unit": "members"}]}
        with mock.patch("nestor.wall_cards.show_card", lambda card_id, now=None: {"name": "Custom"}):
            self.assertEqual(card_types.make_custom(json.dumps(spec), NOW)["made"], "Custom")
        self.assertEqual([card["name"] for card in wall_cards.read_store()["cards"]], ["Custom"])

# The old named cards move over once, after a backup, and are only hidden until Aden says to delete them
class MoveTests(CardTypesTestCase):
    # The board's five old cards become picks and a delivery; the backup has them all
    def test_move_old_cards(self):
        old = [{"id": "a1", "name": "LX at the Yard", "kind": "live", "source": {"type": "buses", "stop": "The Yard",
                                                                               "route": "LX"}},
               {"id": "a2", "name": "30-second timer", "kind": "timer", "source": {}},
               {"id": "a3", "name": "College Ave", "kind": "live", "favourite": True, "source": {"type": "web"}},
               {"id": "a4", "name": "Weather", "kind": "weather", "source": {"type": "weather"}},
               {"id": "a5", "name": "FedEx delivery (signature required)", "kind": "plan",
                "source": {"type": "plan", "plan": "FedEx delivery (signature required)"}},
               {"id": "a6", "name": "Something else", "kind": "fact", "source": {}}]
        wall_cards.write_store({"cards": old, "ideas": []})
        moved = card_types.move_old_cards(NOW)
        self.assertEqual(len(moved), 5)
        with open(card_types.OLD_CARDS_BACKUP, encoding="utf-8") as backup:
            self.assertEqual(len(json.load(backup)["cards"]), 6)
        state = card_types.read_state()
        self.assertEqual([pick["name"] for pick in state["picks"]["buses"]], ["LX at the Yard", "College Ave"])
        self.assertEqual(state["picks"]["buses"][1]["answers"]["layout"], "street")
        self.assertEqual(state["picks"]["timer"][0]["answers"], {"length": "30"})
        self.assertEqual(state["packages"][0]["note"], "needs your signature")
        self.assertEqual(len(wall_cards.read_store()["cards"]), 6)  # kept until Aden says
        with mock.patch("nestor.wall_cards.wall_card", lambda card, now: card):
            self.assertEqual([card["name"] for card in wall_cards.wall_cards(NOW)], ["Something else"])
        self.assertEqual(card_types.move_old_cards(NOW), [])  # only once
        self.assertEqual(card_types.delete_moved_cards(), [card["name"] for card in old[:5]])
        self.assertEqual(len(wall_cards.read_store()["cards"]), 1)

# The wall's live feed carries the cards
class LiveFeedTests(CardTypesTestCase):
    # The feed has the types, the cards up and what's asking
    def test_live_state_has_cards(self):
        from nestor import wall_live
        announcer = mock.Mock(words_playing=False, words="")
        announcer.quiet_hours.is_quiet.return_value = False
        card_types.request("timer", {}, now=NOW)
        feed = wall_live.live_state(announcer, NOW)
        self.assertEqual(len(feed["cards"]["types"]), 13)
        self.assertEqual(feed["cards"]["asking"]["question"], "How long, boss?")

# Lengths and names read the way people say them
class WordsTests(unittest.TestCase):
    # Spoken lengths
    def test_lengths(self):
        self.assertEqual(card_types.parse_length("30 seconds"), 30)
        self.assertEqual(card_types.parse_length("an hour and a half"), 5400)
        self.assertEqual(card_types.parse_length("ten minutes"), 600)
        self.assertEqual(card_types.parse_length("1:30"), 90)
        self.assertIsNone(card_types.parse_length("banana"))
        self.assertEqual(card_types.length_name(30), "30 seconds")
        self.assertEqual(card_types.length_name(5400), "1 h 30 min")

# Run on its own
if __name__ == "__main__":
    unittest.main()

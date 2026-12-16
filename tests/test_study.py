# Tests for study sessions: John's questions, where the end lands, past midnight, ringing after a restart, ending
# early, replacing a session, the wall card's words and John's tools
# (run with: .venv/Scripts/python -m unittest discover tests)
import datetime
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import john_tools
from nestor import study
from nestor import timers
from nestor import wall_live
DAY = datetime.date(2026, 12, 16)

# A time on the test day (or the next, past midnight)
def at(hour, minute=0, second=0, days=0):
    return datetime.datetime.combine(DAY + datetime.timedelta(days=days), datetime.time(hour, minute, second))

# Each test gets its own study file
class StudyTestCase(unittest.TestCase):
    # A fresh file, and nothing ringing
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path_patch = mock.patch("nestor.study.STUDY_PATH", os.path.join(folder.name, "study_session.json"))
        path_patch.start()
        self.addCleanup(path_patch.stop)
        scheduler_patch = mock.patch("nestor.timers.scheduler", None)
        scheduler_patch.start()
        self.addCleanup(scheduler_patch.stop)

    # Start a session from 24-hour times, at the given moment
    def start(self, focus, rest, start, end, now, replace=False):
        return study.start_session(focus, rest, start, end, replace=replace, now=now)

# John asks only for what wasn't said, one question at a time
class QuestionTests(StudyTestCase):
    # "Study with me, 45 and 15, until 9" needs only the start
    def test_only_the_start_missing(self):
        reply = self.start("45", "15", "", "21:00", at(14, 50))
        self.assertEqual(reply["missing"], ["start"])
        self.assertEqual(reply["ask"], "When do you want to start?")
        self.assertEqual(reply["heard"]["focus"], 45)
        self.assertIsNone(study.saved_session())

    # Nothing said: the first question is the focus length, then the rest in order
    def test_questions_in_order(self):
        self.assertEqual(self.start("", "", "", "", at(14))["ask"], "How long do you want to focus for?")
        self.assertEqual(self.start("45", "", "", "", at(14))["ask"], "And how long for breaks?")
        self.assertEqual(self.start("45", "15", "now", "", at(14))["ask"], "And when do you want to finish?")

    # Everything said: no question, it starts and reads back in one line
    def test_all_said_starts(self):
        reply = self.start("45", "15", "now", "20:45", at(15))
        self.assertNotIn("ask", reply)
        self.assertEqual(reply["read_back"], "45 on, 15 off, 3 to 8:45. You're on.")
        self.assertEqual(reply["note"], "")
        self.assertEqual(reply["started"]["state"], "focus")

    # "The usual" is 45 and 15 before any session, then the last session's lengths
    def test_the_usual(self):
        reply = self.start("usual", "usual", "now", "16:00", at(15))
        self.assertEqual((reply["started"]["focus"], reply["started"]["break"]), (45, 15))
        self.start("50", "10", "now", "17:00", at(15, 1), replace=True)
        study.end_session(at(15, 2))
        reply = self.start("the usual", "usual", "now", "18:00", at(15, 30))
        self.assertEqual((reply["started"]["focus"], reply["started"]["break"]), (50, 10))

    # A length that makes no sense is refused with the reason
    def test_bad_length(self):
        with self.assertRaises(ValueError):
            self.start("500", "15", "now", "21:00", at(15))
        with self.assertRaises(ValueError):
            self.start("lots", "15", "now", "21:00", at(15))

    # A start said a few minutes late is today; one long gone is tomorrow
    def test_start_times(self):
        self.assertEqual(study.read_start("15:00", at(15, 10)), at(15))
        self.assertEqual(study.read_start("15:00", at(17)), at(15, days=1))
        self.assertEqual(study.read_start("now", at(15, 10, 30)), at(15, 10))

# Where the end lands
class EndTests(StudyTestCase):
    # An end in a break moves back to the close of the last focus block, and says so
    def test_end_in_a_break(self):
        reply = self.start("45", "15", "15:00", "21:00", at(14, 50))
        self.assertEqual(reply["started"]["end"], at(20, 45).isoformat())
        self.assertEqual(reply["note"], "That lands in a break, so you finish at 8:45.")
        self.assertEqual(reply["read_back"], "45 on, 15 off, 3 to 8:45. You're on.")
        self.assertEqual(reply["started"]["blocks"], 6)

    # An end in the middle of a break too
    def test_end_mid_break(self):
        reply = self.start("45", "15", "15:00", "16:50", at(14, 50))
        self.assertEqual(reply["started"]["end"], at(16, 45).isoformat())
        self.assertIn("lands in a break", reply["note"])

    # An end in a focus block cuts that block short, and says so
    def test_end_in_focus(self):
        reply = self.start("45", "15", "15:00", "16:20", at(14, 50))
        self.assertEqual(reply["started"]["end"], at(16, 20).isoformat())
        self.assertEqual(reply["note"], "That cuts the last focus block to 20 minutes.")
        last = study.blocks(study.saved_session())[-1]
        self.assertEqual((last["kind"], last["start"], last["end"]), ("focus", at(16), at(16, 20)))

    # An end right at a focus block's close needs no note
    def test_end_on_time(self):
        self.assertEqual(self.start("45", "15", "15:00", "16:45", at(14, 50))["note"], "")

    # "Change the end to 8": trimmed the same way, and only into the future
    def test_change_end(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        reply = study.change_session("20:00", now=at(16, 10))
        self.assertEqual(reply["changed"]["end"], at(19, 45).isoformat())
        self.assertEqual(reply["note"], "That lands in a break, so you finish at 7:45.")
        with self.assertRaises(ValueError):
            study.change_session("16:00", now=at(16, 10))

    # Changing the end moves only the session's own switches, never the timers and alarms
    def test_change_leaves_timers(self):
        with mock.patch("nestor.timers.write_items") as write_items, mock.patch("nestor.timers.cancel") as cancel:
            self.start("45", "15", "15:00", "21:00", at(14, 50))
            study.change_session("20:00", now=at(16, 10))
            study.end_session(at(17))
        write_items.assert_not_called()
        cancel.assert_not_called()

# A session that runs past midnight
class MidnightTests(StudyTestCase):
    # 11 PM to 1:30 AM: blocks run on into the next day, and the clock finds the right one
    def test_past_midnight(self):
        reply = self.start("45", "15", "23:00", "1:30", at(22, 55))
        self.assertEqual(reply["started"]["end"], at(1, 30, days=1).isoformat())
        session = study.saved_session()
        place = study.where(session, at(0, 20, days=1))
        self.assertEqual((place["state"], place["block"]["start"]), ("focus", at(0, days=1)))
        self.assertEqual(study.where(session, at(23, 50))["state"], "break")
        moments = [moment for moment, line in study.switches(session)]
        self.assertEqual(moments[-1], at(1, 30, days=1))
        self.assertIn("until twelve.", [segment["line2"] for segment in study.card_segments(session)])

# The switches ring once each, after a restart too
class RingTests(StudyTestCase):
    # A scheduler without its background loop, with the rings it would make written down
    def make_scheduler(self):
        scheduler = study.StudyScheduler.__new__(study.StudyScheduler)
        scheduler.rang = []
        scheduler.ring = lambda session, line: scheduler.rang.append(line)
        return scheduler

    # Each switch rings once, saying what's next, the later start and the end included
    def test_switches_ring_once(self):
        self.start("45", "15", "15:00", "16:45", at(14, 50))
        scheduler = self.make_scheduler()

        # Every few seconds from before the start to after the end
        for second in range(0, 2 * 3600, 15):
            scheduler.check(at(14, 55) + datetime.timedelta(seconds=second))
        self.assertEqual(scheduler.rang, ["Time to focus, 45 minutes.", "Break time, 15 minutes.",
                                          "Back to it, 45 minutes.", "That's the session, done."])

    # A restart mid-session neither repeats a switch nor skips one it missed by a few minutes
    def test_restart_mid_session(self):
        self.start("45", "15", "15:00", "17:45", at(14, 50))
        first = self.make_scheduler()
        first.check(at(15, 44, 50))
        first.check(at(15, 45, 1))
        self.assertEqual(first.rang, ["Break time, 15 minutes."])
        again = self.make_scheduler()  # Nestor restarted: a new scheduler reads the saved check
        again.check(at(15, 45, 3))
        self.assertEqual(again.rang, [])
        again.check(at(16, 4))  # down from 15:45 to 16:04: "Back to it" at 16:00 is 4 minutes late, so it rings
        self.assertEqual(again.rang, ["Back to it, 45 minutes."])

    # A switch missed by more than 10 minutes doesn't ring, and the card follows the clock either way
    def test_long_restart(self):
        self.start("45", "15", "15:00", "17:45", at(14, 50))
        scheduler = self.make_scheduler()
        scheduler.check(at(15, 30))
        scheduler.check(at(16, 20))
        self.assertEqual(scheduler.rang, [])
        self.assertEqual(study.where(study.saved_session(), at(16, 20))["state"], "focus")

    # Ringing goes through the timers' ringing, one at a time, saying the switch and lasting up to 5 minutes
    def test_rings_like_an_alarm(self):
        ring = mock.Mock()
        with mock.patch("nestor.timers.scheduler", SimpleNamespace(ring=ring)):
            study.StudyScheduler.ring(None, {"id": "abc123"}, "Break time, 15 minutes.")
        item = ring.call_args.args[0]
        self.assertEqual(item["kind"], "study")
        self.assertEqual(timers.ring_line(item, at(15, 45)), "Break time, 15 minutes.")
        self.assertEqual(wall_live.ring_card(item, at(15, 45))["title"], "Break time, 15 minutes")

    # While a switch rings, its words become the card's two big lines (Stop sits under them)
    def test_ring_lines(self):
        item = {"id": "study-abc123", "kind": "study", "label": "Study session", "line": "Break time, 15 minutes."}
        card = wall_live.ring_card(item, at(15, 45))
        self.assertEqual((card["line1"], card["line2"]), ("Break time", "15 minutes."))
        self.assertEqual(study.ring_lines("Time to focus, 45 minutes."), ("Time to focus", "45 minutes."))
        self.assertEqual(study.ring_lines("Back to it, 1 hour."), ("Back to it", "1 hour."))
        self.assertEqual(study.ring_lines("That's the session, done."), ("That's the session", "done."))
        self.assertEqual(study.ring_lines("Done."), ("Done", ""))

    # Snoozing a study switch only stops it: nothing is set again, so later switches keep their times
    def test_snooze_stops(self):
        timer_scheduler = timers.TimerScheduler.__new__(timers.TimerScheduler)
        timer_scheduler.stop_request = "snooze"
        timer_scheduler.announcer = mock.Mock()
        with mock.patch("nestor.timers.save_item") as save_item:
            timer_scheduler.after_ringing({"id": "study-1", "kind": "study", "label": "Study session", "line": "x"})
        save_item.assert_not_called()

# Ending early and replacing
class EndingTests(StudyTestCase):
    # Ending early: no more switches, and the card says it's finished for 10 minutes
    def test_end_early(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        reply = study.end_session(at(17, 10))
        self.assertEqual((reply["blocks_done"], reply["blocks"]), (2, 6))
        session = study.saved_session()
        self.assertEqual(study.where(session, at(17, 15))["state"], "finished")
        self.assertEqual(study.switches(session)[-1][0], at(17))
        finished = study.card_segments(session)[-1]
        self.assertEqual((finished["line1"], finished["line2"], finished["small"]),
                         ("That's it", "for now.", "2 of 6 blocks done"))
        self.assertIsNotNone(study.wall_state(at(17, 19)))
        self.assertIsNone(study.wall_state(at(17, 21)))
        self.assertFalse(study.status(at(17, 30))["running"])

    # Ending a session that hasn't started calls it off
    def test_end_before_start(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        self.assertTrue(study.end_session(at(14, 55))["ended"])
        self.assertIsNone(study.saved_session())
        self.assertFalse(study.end_session(at(14, 56))["ended"])

    # A running session is only replaced after a yes, and its ring stops
    def test_replace(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        reply = self.start("30", "5", "now", "18:00", at(16))
        self.assertEqual(reply["ask"], "You've got a session on until 8:45. Replace it?")
        self.assertEqual(study.saved_session()["focus"], 45)
        ringing = SimpleNamespace(ringing={"kind": "study"}, stop=mock.Mock())
        with mock.patch("nestor.timers.scheduler", ringing):
            reply = self.start("30", "5", "now", "18:00", at(16), replace=True)
        ringing.stop.assert_called_once()
        self.assertEqual(study.saved_session()["focus"], 30)
        self.assertEqual(reply["started"]["state"], "focus")

    # A timer or alarm ringing is never stopped by the study session
    def test_other_rings_left_alone(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        ringing = SimpleNamespace(ringing={"kind": "alarm"}, stop=mock.Mock())
        with mock.patch("nestor.timers.scheduler", ringing):
            study.end_session(at(16))
        ringing.stop.assert_not_called()

# The wall card's words
class CardTests(StudyTestCase):
    # Times on the hour are spelled out, the rest are numbers
    def test_card_clock(self):
        self.assertEqual(study.card_clock(at(17)), "five")
        self.assertEqual(study.card_clock(at(12)), "twelve")
        self.assertEqual(study.card_clock(at(0)), "twelve")
        self.assertEqual(study.card_clock(at(17, 15)), "5:15")
        self.assertEqual(study.card_clock(at(12, 45)), "12:45")

    # Every stretch: before the start, focus, break, the last block, finished
    def test_segments(self):
        self.start("45", "15", "15:00", "17:45", at(14, 50))
        segments = study.card_segments(study.saved_session())
        words = [(segment["line1"], segment["line2"], segment["tone"]) for segment in segments]
        self.assertEqual(words[0], ("Starting", "at three.", "gray"))
        self.assertEqual(words[1], ("Focus", "until 3:45.", "amber"))
        self.assertEqual(words[2], ("Take a break", "until four.", "green"))
        self.assertEqual(words[-1], ("That's it", "for now.", "gray"))
        self.assertEqual(segments[1]["small"], "{left} left, then a 15 minute break")
        self.assertEqual(segments[-2]["small"], "{left} left, then you're done")
        self.assertEqual(segments[-1]["small"], "3 of 3 blocks done")

    # The longest lines: "until twelve." and "until 12:45."
    def test_longest_lines(self):
        self.start("45", "15", "11:15", "12:45", at(11))
        second_lines = [segment["line2"] for segment in study.card_segments(study.saved_session())]
        self.assertIn("until twelve.", second_lines)
        self.assertIn("until 12:45.", second_lines)

    # Closed stays closed until asked for; a new session opens again
    def test_close_and_show(self):
        self.start("45", "15", "now", "17:45", at(15))
        self.assertTrue(study.card_showing(at(15, 5)))
        study.change_session(card="close", now=at(15, 5))
        self.assertFalse(study.card_showing(at(15, 6)))
        self.assertTrue(study.wall_state(at(15, 6))["closed"])
        study.change_session(card="show", now=at(15, 7))
        self.assertTrue(study.card_showing(at(15, 8)))
        study.change_session(card="close", now=at(15, 9))
        self.start("30", "5", "now", "17:00", at(15, 10), replace=True)
        self.assertTrue(study.card_showing(at(15, 11)))

    # The card comes back after a restart: it's read from the saved file
    def test_card_after_restart(self):
        self.start("45", "15", "now", "17:45", at(15))
        self.assertEqual(study.read_state()["session"]["focus"], 45)
        self.assertEqual(study.wall_state(at(15, 50))["segments"][1]["line1"], "Take a break")

    # How long is left, in the card's words
    def test_status_words(self):
        self.start("45", "15", "15:00", "21:00", at(14, 50))
        self.assertEqual(study.status(at(15, 21))["said"],
                         "24 minutes left of focus, then a 15 minute break. The session ends at 8:45.")
        self.assertEqual(study.status(at(20, 21))["said"], "24 minutes left of focus, then you're done.")

# John's tools for study sessions
class ToolTests(StudyTestCase):
    # The four tools are there, for the connector too, and none is strict (John's tool grammar stays small)
    def test_definitions(self):
        names = ("start_study_session", "study_session_status", "change_study_session", "end_study_session")
        john = {tool["name"]: tool for tool in john_tools.tool_definitions()}
        connector = {tool["name"] for tool in john_tools.connector_tool_definitions()}

        # Each of them
        for name in names:
            self.assertIn(name, connector)
            self.assertFalse(john[name]["strict"])
        self.assertLessEqual(len([tool for tool in john.values() if tool["strict"]]), 14)

    # John's calls reach the study session
    def test_calls(self):
        tools = john_tools.JohnTools.__new__(john_tools.JohnTools)
        reply = json.loads(tools.call("start_study_session", {"focus": "45", "break": "15", "start": "",
                                                              "end": "21:00", "replace": False}))
        self.assertEqual(reply["ask"], "When do you want to start?")
        reply = json.loads(tools.call("start_study_session", {"focus": "45", "break": "15", "start": "now",
                                                              "end": "23:59", "replace": False}))
        self.assertIn("read_back", reply)
        self.assertTrue(json.loads(tools.call("study_session_status", {}))["running"])
        self.assertEqual(json.loads(tools.call("change_study_session", {"end": "", "card": "close"}))["note"], "")
        self.assertTrue(json.loads(tools.call("end_study_session", {}))["ended"])

# Run on its own
if __name__ == "__main__":
    unittest.main()

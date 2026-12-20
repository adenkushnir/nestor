# Tests for a tap on the wall stopping whatever Nestor is saying on its own (an alert, Claude's news, the briefing):
# it's cut off and dropped, with what was waiting (run with: .venv/Scripts/python -m unittest discover tests)
import queue
import threading
import unittest
from types import SimpleNamespace
from nestor import announcer as announcer_module

# An announcer with no speaker or worker threads: a queue, and a speaker that only notes being cut off
def make_announcer(playing):
    announcer = object.__new__(announcer_module.Announcer)
    announcer.jobs = queue.Queue()
    announcer.playing = playing
    announcer.speaker = SimpleNamespace(interrupted=threading.Event())
    return announcer

class StopSpeakingTest(unittest.TestCase):
    # Something being said is cut off, and what was waiting is dropped (its senders hear "interrupted")
    def test_stops_and_drops(self):
        announcer = make_announcer(playing=True)
        waiting = announcer_module.Done()
        announcer.jobs.put((["Claude's done with Datebook."], waiting, True, None))
        with self.assertLogs("nestor.announcer", level="INFO") as logged:
            self.assertTrue(announcer.stop_speaking("the wall"))
        self.assertTrue(announcer.speaker.interrupted.is_set())
        self.assertTrue(announcer.jobs.empty())
        self.assertEqual(waiting.result, "interrupted")
        self.assertIn("Stopped what Nestor was saying, from the wall", logged.output[0])

    # A message only queued (not started yet) is dropped too
    def test_queued_only(self):
        announcer = make_announcer(playing=False)
        announcer.jobs.put((["Good evening."], announcer_module.Done(), True, None))
        self.assertTrue(announcer.stop_speaking())
        self.assertTrue(announcer.jobs.empty())

    # With nothing being said, a tap stops nothing
    def test_nothing_to_stop(self):
        announcer = make_announcer(playing=False)
        self.assertFalse(announcer.stop_speaking())
        self.assertFalse(announcer.speaker.interrupted.is_set())

if __name__ == "__main__":
    unittest.main()

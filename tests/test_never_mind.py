# Tests for "never mind": short phrases with it end a conversation in silence, and said over John's answer on the
# board it cuts him off (run with: .venv/Scripts/python -m unittest discover tests)
import threading
import unittest
from types import SimpleNamespace
from nestor import john as john_module
from tests.test_word_spotting import FakeSpotter

class WantsToStopTest(unittest.TestCase):
    # Short phrases with "never mind" or "forget it", and the old stop words, end it
    def test_short_phrases_stop(self):
        # Each of these ends the conversation
        for words in ["Never mind.", "never mind John", "oh, never mind", "nevermind", "no forget it",
                      "forget about it", "thanks", "that's all", "Remind.", "mind"]:
            self.assertTrue(john_module.wants_to_stop(words), words)

    # Longer sentences with it, and ordinary requests, still go to Claude
    def test_questions_go_on(self):
        # None of these end it
        for words in ["never mind the weather, what's on tomorrow?", "cancel my timer", "what's on tomorrow",
                      "is there nothing on", "remind me at five", "", None]:
            self.assertFalse(john_module.wants_to_stop(words), words)

# A microphone that hands out silent frames
class FakeMicrophone:
    # Not recording at first
    def __init__(self):
        self.started = 0
        self.stopped = 0

    # Count starts
    def start(self):
        self.started += 1

    # 80 ms of silence
    def read(self):
        return [0] * 1280

    # Count stops
    def stop(self):
        self.stopped += 1

# An announcer whose say() finishes after a set number of microphone frames, and that notes interruptions
class FakeAnnouncer:
    # How many frames the answer lasts
    def __init__(self, microphone, frames):
        self.microphone = microphone
        self.frames = frames
        self.interrupted = False
        self.done = threading.Event()

    # Start "saying" it; it's done once enough frames were read
    def say(self, text, with_chime=True):
        reads = [0]
        original_read = self.microphone.read

        # Count each frame read, finishing the answer after the last one
        def counting_read():
            reads[0] += 1
            if reads[0] >= self.frames:
                self.done.set()
            return original_read()
        self.microphone.read = counting_read
        return self.done

    # Cut short
    def interrupt(self):
        self.interrupted = True

# A John with only what speak_answer needs
def make_john(talk_over, frames):
    john = object.__new__(john_module.John)
    john.recorder = FakeMicrophone()
    john.announcer = FakeAnnouncer(john.recorder, frames)
    john.talk_over = talk_over
    john.cancelled = threading.Event()
    return john

class SpeakAnswerTest(unittest.TestCase):
    # "Never mind" heard for 3 frames in a row cuts him off, and the conversation is marked stopped
    def test_never_mind_cuts_him_off(self):
        john = make_john(FakeSpotter([(False, ""), (False, "never mind")]), frames=50)
        john.speak_answer("The weather today is sunny with a high of 50.")
        self.assertTrue(john.announcer.interrupted)
        self.assertTrue(john.cancelled.is_set())
        self.assertEqual(john.recorder.stopped, 1)

    # A guess that flickers for a frame or two doesn't cut him off
    def test_brief_guess_ignored(self):
        john = make_john(FakeSpotter([(False, "never mind"), (False, "never mind"), (False, ""), (False, "")]),
                         frames=20)
        john.speak_answer("Sure.")
        self.assertFalse(john.announcer.interrupted)
        self.assertFalse(john.cancelled.is_set())

    # Just "mind" (from his own "remind") never cuts him off
    def test_part_of_the_phrase_ignored(self):
        john = make_john(FakeSpotter([(False, "mind")]), frames=20)
        john.speak_answer("What should I remind you about?")
        self.assertFalse(john.announcer.interrupted)

    # Without word-spotting (the PC) he just talks
    def test_no_spotting(self):
        john = make_john(None, frames=1)
        john.announcer.done.set()
        john.speak_answer("Sure.")
        self.assertEqual(john.recorder.started, 0)
        self.assertFalse(john.announcer.interrupted)

if __name__ == "__main__":
    unittest.main()

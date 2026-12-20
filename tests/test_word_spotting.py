# Tests for "Hey John" word-spotting on the board: Vosk fed the microphone live, deciding once you've stopped talking
# (run with: .venv/Scripts/python -m unittest discover tests)
import json
import time
import unittest
from types import SimpleNamespace
from nestor import john as john_module
from nestor import speech_to_text

# A stand-in for VoskSpotter: answers each frame from a script, and finish() with the finished words. raw is what
# Vosk heard with "[unk]" for other words (the words themselves unless given)
class FakeSpotter:
    # Remember the script of (finished, words) answers, the finished words and the raw words
    def __init__(self, answers, finished_words="", raw=None):
        self.answers = list(answers)
        self.finished_words = finished_words
        self.given_raw = raw
        self.raw = ""
        self.resets = 0
        self.finishes = 0

    # The next scripted answer (the last one repeats)
    def feed(self, samples):
        finished, words = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        self.raw = words if self.given_raw is None else self.given_raw
        return finished, words

    # The scripted finished words
    def finish(self):
        self.finishes += 1
        self.raw = self.finished_words if self.given_raw is None else self.given_raw
        return self.finished_words

    # Count fresh starts
    def reset(self):
        self.resets += 1

# A stand-in for the speech detector: a voice or not for each frame, from a script
class FakeDetector:
    # Remember the script of True (a voice) / False (quiet)
    def __init__(self, voices):
        self.voices = list(voices)

    # 1.0 for a voice, 0.0 for quiet (the last one repeats)
    def predict(self, samples):
        voice = self.voices.pop(0) if len(self.voices) > 1 else self.voices[0]
        return 1.0 if voice else 0.0

    # Nothing to clear
    def reset_states(self):
        pass

# A John with only what word-spotting needs
def make_john(spotter, voices):
    john = object.__new__(john_module.John)
    john.spotter = spotter
    john.wake_speech = FakeDetector(voices)
    john.speech_chance = 0.4
    john.spot_quiet = 0.0
    john.spot_fed_at = time.time()
    john.wake_word = None
    john.announcer = SimpleNamespace(busy=lambda: False)
    return john

# Feed frames until John decides (or the frames run out); returns what spotted_wake_word gave and the frame count
def run_frames(john, frames):
    # One frame at a time, as the listening loop does
    for count in range(1, frames + 1):
        rest = john.spotted_wake_word([0] * 1280)
        if rest is not None:
            return rest, count
    return None, frames

class SpottingTest(unittest.TestCase):
    # "Hey John" then quiet: he's called once 0.3 s of quiet has passed
    def test_hey_john_then_quiet(self):
        spotter = FakeSpotter([(False, "hey"), (False, "hey john")], finished_words="hey john")
        john = make_john(spotter, [True, True, False])
        rest, frames = run_frames(john, 20)
        self.assertEqual(rest, "")
        self.assertEqual(frames, 6)  # 2 frames of voice, then 4 quiet frames (0.32 s)
        self.assertEqual(spotter.finishes, 1)

    # A guess of "hi john" that finishes as just "hi" doesn't call him
    def test_guess_that_finishes_without_his_name(self):
        spotter = FakeSpotter([(False, "hi john")], finished_words="hi")
        john = make_john(spotter, [False])
        rest, frames = run_frames(john, 10)
        self.assertIsNone(rest)
        self.assertGreater(spotter.finishes, 0)

    # Still talking after "Hey John": nothing is decided until you stop
    def test_waits_while_talking(self):
        spotter = FakeSpotter([(False, "hey john")], finished_words="hey john")
        john = make_john(spotter, [True])
        rest, frames = run_frames(john, 30)
        self.assertIsNone(rest)
        self.assertEqual(spotter.finishes, 0)

    # A greeting Vosk finished by itself is kept, for the morning routine
    def test_greeting_finished_by_vosk(self):
        spotter = FakeSpotter([(True, "good morning john")])
        john = make_john(spotter, [True])
        john.first_words = None
        self.assertTrue(john.heard_wake_word([0] * 1280, []))
        self.assertEqual(john.first_words, "good morning")

    # Other talk never calls him or finishes early
    def test_other_talk(self):
        spotter = FakeSpotter([(False, ""), (True, "")])
        john = make_john(spotter, [True, False])
        rest, frames = run_frames(john, 10)
        self.assertIsNone(rest)
        self.assertEqual(spotter.finishes, 0)

    # "Hey John" in the middle of other talk (the TV) doesn't call him, and listening starts afresh
    def test_mid_talk_is_ignored(self):
        spotter = FakeSpotter([(True, "hey john")], raw="[unk] [unk] hey john")
        john = make_john(spotter, [True])
        with self.assertLogs("nestor.john", level="INFO") as logged:
            rest, frames = run_frames(john, 5)
        self.assertIsNone(rest)
        self.assertGreater(spotter.resets, 0)
        self.assertIn("mid-talk (spotted: [unk] [unk] hey john)", logged.output[0])

    # One word before it (like "um") still calls him, and the log says what was spotted
    def test_one_word_before_is_fine(self):
        spotter = FakeSpotter([(True, "hey john")], raw="[unk] hey john")
        john = make_john(spotter, [True])
        john.first_words = None
        with self.assertLogs("nestor.john", level="INFO") as logged:
            self.assertTrue(john.heard_wake_word([0] * 1280, []))
        self.assertIn("(spotted: [unk] hey john)", logged.output[-1])

    # Other words are counted only before the wake phrase
    def test_words_before_wake(self):
        self.assertEqual(john_module.words_before_wake("hey john"), 0)
        self.assertEqual(john_module.words_before_wake("[unk] hey john [unk] [unk]"), 1)
        self.assertEqual(john_module.words_before_wake("[unk] [unk] good morning john"), 2)

    # After missed audio (a conversation), word-spotting starts afresh
    def test_gap_starts_afresh(self):
        spotter = FakeSpotter([(False, "")])
        john = make_john(spotter, [False])
        john.spot_fed_at = time.time() - 5
        john.spotted_wake_word([0] * 1280)
        john.spotted_wake_word([0] * 1280)
        self.assertEqual(spotter.resets, 1)

# A stand-in for the vosk module's recognizer: partial and finished results from a script
class FakeRecognizer:
    made = []

    # Remember the phrase list it was made with
    def __init__(self, model, rate, grammar):
        FakeRecognizer.made.append(json.loads(grammar))

    # Never ends a phrase by itself here
    def AcceptWaveform(self, data):
        return False

    # A guess with "[unk]" in it
    def PartialResult(self):
        return json.dumps({"partial": "hey john [unk]"})

    # Finished early
    def FinalResult(self):
        return json.dumps({"text": "hey john [unk]"})

class VoskSpotterTest(unittest.TestCase):
    # Make a spotter on a fake Vosk
    def setUp(self):
        FakeRecognizer.made = []
        fake_vosk = SimpleNamespace(KaldiRecognizer=FakeRecognizer)
        self.spotter = speech_to_text.VoskSpotter(SimpleNamespace(vosk=fake_vosk, model=None), ["hey john"])

    # The phrase list has "[unk]" for everything else, and "[unk]" never reaches the words
    def test_words_without_unk(self):
        self.assertEqual(FakeRecognizer.made[0], ["hey john", "[unk]"])
        self.assertEqual(self.spotter.feed([0, 0]), (False, "hey john"))
        self.assertEqual(self.spotter.raw, "hey john [unk]")
        self.assertEqual(self.spotter.finish(), "hey john")

    # A fresh recognizer is made only after audio was fed
    def test_reset_only_after_feeding(self):
        self.spotter.reset()
        self.assertEqual(len(FakeRecognizer.made), 1)
        self.spotter.feed([0, 0])
        self.spotter.reset()
        self.assertEqual(len(FakeRecognizer.made), 2)

if __name__ == "__main__":
    unittest.main()

# Tests for John's live hearing: the audio sent to OpenAI while you talk, the words coming back, the fallbacks when it
# fails, and Whisper (not Vosk) hearing "Hey John" and filling in wherever it's installed
# (run with: .venv/Scripts/python -m unittest discover tests)
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import john as john_module
from nestor import speech_to_text

# A stand-in for OpenAI's live connection: keeps what's sent and answers a commit with the given words (or an error)
class FakeConnection:
    # Remember what to answer with, and how long closing takes
    def __init__(self, words=None, error=None, closing_seconds=0):
        self.sent = []
        self.words = words
        self.error = error
        self.closing_seconds = closing_seconds

    # Opened with "with"
    def __enter__(self):
        return self

    # Closed at the end of "with" (waiting for OpenAI's goodbye)
    def __exit__(self, *details):
        time.sleep(self.closing_seconds)
        return False

    # Keep each message sent
    def send(self, message):
        self.sent.append(message)

    # After the commit: the words, or the error
    def __iter__(self):
        # An error stands in for the words
        if self.error:
            yield SimpleNamespace(type="error", error=self.error)
        else:
            yield SimpleNamespace(type="session.updated")
            yield SimpleNamespace(type="conversation.item.input_audio_transcription.completed", transcript=self.words)

# A stand-in OpenAI client whose live connection is the given fake
def fake_client(connection):
    return SimpleNamespace(realtime=SimpleNamespace(connect=lambda **options: connection))

class LiveHearingTest(unittest.TestCase):
    # The audio fed in reaches OpenAI at 24 kHz, and the words come back after the commit
    def test_words_come_back(self):
        connection = FakeConnection(words=" Show me today's weather. ")
        live = speech_to_text.LiveHearing(fake_client(connection), "gpt-live-transcribe")
        live.feed([0] * 1280)
        live.feed([100] * 1280)
        self.assertEqual(live.finish(), "Show me today's weather.")
        kinds = [message["type"] for message in connection.sent]
        self.assertEqual(kinds, ["session.update", "input_audio_buffer.append", "input_audio_buffer.append",
                                 "input_audio_buffer.commit"])
        session = connection.sent[0]["session"]["audio"]["input"]
        self.assertEqual(session["format"]["rate"], 24000)
        self.assertIsNone(session["turn_detection"])

    # The words reach John as soon as they arrive, not after the connection has closed
    def test_words_before_the_close(self):
        connection = FakeConnection(words="What's the weather outside?", closing_seconds=2)
        live = speech_to_text.LiveHearing(fake_client(connection), "gpt-live-transcribe")
        started = time.time()
        self.assertEqual(live.finish(), "What's the weather outside?")
        self.assertLess(time.time() - started, 1)

    # A recording that started again throws away what was sent
    def test_clear_starts_afresh(self):
        connection = FakeConnection(words="Hi")
        live = speech_to_text.LiveHearing(fake_client(connection), "gpt-live-transcribe")
        live.feed([0] * 1280)
        live.clear()
        live.finish()
        self.assertEqual(connection.sent[2]["type"], "input_audio_buffer.clear")

    # An error from OpenAI leaves no words, so the recording is sent the usual way
    def test_error_falls_back_to_the_recording(self):
        connection = FakeConnection(error="bad model")
        hearing = speech_to_text.OpenAIText.__new__(speech_to_text.OpenAIText)
        hearing.transcribe = mock.Mock(return_value="from the recording")
        live = speech_to_text.LiveHearing(fake_client(connection), "gpt-live-transcribe")
        self.assertEqual(hearing.finish_live(live, [1, 2, 3]), "from the recording")
        hearing.transcribe.assert_called_once_with([1, 2, 3])

    # A dropped session sends no commit and finishes quietly
    def test_drop_sends_no_commit(self):
        connection = FakeConnection(words="unused")
        live = speech_to_text.LiveHearing(fake_client(connection), "gpt-live-transcribe")
        live.drop()
        self.assertTrue(live.done.wait(2))
        self.assertNotIn("input_audio_buffer.commit", [message["type"] for message in connection.sent])

    # 80 ms at 16 kHz becomes 80 ms at 24 kHz
    def test_rate_change(self):
        self.assertEqual(len(speech_to_text.to_live_rate([0] * 1280)), 1920)

class LoadingTest(unittest.TestCase):
    # With faster-whisper installed, OpenAI falls back on Whisper and "Hey John" is heard by tiny Whisper (no Vosk)
    def test_whisper_instead_of_vosk(self):
        settings = {"speech_to_text": "openai", "whisper_model": "base.en", "john_wake_whisper": "tiny.en"}
        made = []

        # A Whisper that only remembers its model
        class FakeWhisper(speech_to_text.WhisperText):
            # Keep the model name only
            def __init__(self, model_name):
                made.append(model_name)
                self.name = model_name
        with mock.patch.object(speech_to_text, "WhisperText", FakeWhisper), \
                mock.patch.object(speech_to_text, "has_whisper", return_value=True), \
                mock.patch("openai.OpenAI"):
            main = speech_to_text.load_speech_to_text(settings, {"OPENAI_API_KEY": "test"})
            wake = speech_to_text.load_wake_speech_to_text(settings, main)
        self.assertEqual(main.live_model, "gpt-live-transcribe")
        self.assertIsInstance(main.fallback, FakeWhisper)
        self.assertEqual(made, ["base.en", "tiny.en"])
        self.assertIsNot(wake, main.fallback)

    # An empty openai_live_model turns live hearing off
    def test_live_off(self):
        settings = {"speech_to_text": "openai", "openai_live_model": ""}
        with mock.patch.object(speech_to_text, "WhisperText", mock.Mock()), \
                mock.patch.object(speech_to_text, "has_whisper", return_value=True), \
                mock.patch("openai.OpenAI"):
            main = speech_to_text.load_speech_to_text(settings, {"OPENAI_API_KEY": "test"})
        self.assertIsNone(main.start_live())

    # local_hearing "vosk" makes a PC with Whisper hear "Hey John" with Vosk, like the board
    def test_vosk_chosen_over_whisper(self):
        settings = {"speech_to_text": "openai", "local_hearing": "vosk"}

        # A Vosk that only remembers its model folder
        class FakeVosk(speech_to_text.VoskText):
            # Keep the folder name only
            def __init__(self, model_folder):
                self.folder = model_folder
                self.name = "Vosk"

        # A Whisper that never loads (it mustn't be picked)
        class FakeWhisper(speech_to_text.WhisperText):
            # Load nothing
            def __init__(self, model_name):
                self.name = model_name
        with mock.patch.object(speech_to_text, "VoskText", FakeVosk), \
                mock.patch.object(speech_to_text, "WhisperText", FakeWhisper), \
                mock.patch.object(speech_to_text, "has_whisper", return_value=True), \
                mock.patch("openai.OpenAI"):
            main = speech_to_text.load_speech_to_text(settings, {"OPENAI_API_KEY": "test"})
            wake = speech_to_text.load_wake_speech_to_text(settings, main)
        self.assertIsInstance(main.fallback, FakeVosk)
        self.assertIs(wake, main.fallback)

# A stand-in for live hearing that keeps the frames it's fed
class FakeLive:
    # Start with nothing fed
    def __init__(self):
        self.fed = []
        self.cleared = 0
        self.dropped = False

    # Keep the frame
    def feed(self, frame):
        self.fed.append(frame)

    # Count the fresh starts
    def clear(self):
        self.cleared += 1

    # Note the drop
    def drop(self):
        self.dropped = True

class RecordTest(unittest.TestCase):
    # A John with just enough to record: a microphone giving these frames and a speech detector scoring them
    def make_john(self, frames, chances):
        john = john_module.John.__new__(john_module.John)
        john.speech_chance = 0.4
        john.cancelled = threading.Event()
        john.announcer = SimpleNamespace(speaking=False)
        frame_list = iter(frames)
        john.recorder = SimpleNamespace(read=lambda: next(frame_list))
        chance_list = iter(chances)
        john.speech = SimpleNamespace(reset_states=lambda: None, predict=lambda frame: next(chance_list))
        return john

    # Live hearing gets the few frames before the speech, then every frame to the end, in order
    def test_feeds_from_just_before_the_speech(self):
        frames = [[number] for number in range(30)]
        chances = [0.0] * 10 + [0.9] * 5 + [0.0] * 15
        john = self.make_john(frames, chances)
        live = FakeLive()
        samples = john.record(6, live=live)
        first = 10 - john_module.LIVE_LEAD_FRAMES
        self.assertEqual(live.fed, frames[first:len(samples)])

    # Nobody speaking feeds nothing, and hearing it closes the live session
    def test_silence_feeds_nothing(self):
        john = self.make_john([[0]] * 100, [0.0] * 100)
        live = FakeLive()
        with mock.patch.object(john_module.time, "time", side_effect=[0, 0] + [10] * 10):
            samples = john.record(0.5, live=live)
        self.assertEqual((samples, live.fed), ([], []))
        self.assertEqual(john.hear(samples, live), "")
        self.assertTrue(live.dropped)

if __name__ == "__main__":
    unittest.main()

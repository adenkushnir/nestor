# Tests for John keeping quiet while you talk to him (alerts and Claude's news wait for the conversation to end), and
# for short sounds and WAVs played as longer mp3 copies the speaker doesn't drop
import os
import queue
import tempfile
import threading
import unittest
from unittest import mock
import numpy
import soundfile
from nestor import announcer as announcer_module

# Make an Announcer with no speaker or worker threads, so what it queues can be looked at
def make_announcer():
    announcer = announcer_module.Announcer.__new__(announcer_module.Announcer)
    announcer.jobs = queue.Queue()
    announcer.held_lock = threading.Lock()
    announcer.talk_lock = threading.Lock()
    announcer.talking = False
    announcer.talk_held = []
    announcer.quiet_hours = mock.Mock(is_quiet=mock.Mock(return_value=False))
    return announcer

# The texts waiting in the queue, oldest first
def queued_texts(announcer):
    texts = []

    # Each job in turn
    while not announcer.jobs.empty():
        texts += announcer.jobs.get_nowait()[0]
    return texts

# Holding John's own news during a conversation, and saying it afterwards
class QuietWhileTalkingTests(unittest.TestCase):
    # No history file or lights
    def setUp(self):
        patches = [mock.patch.object(announcer_module, "add_to_history"),
                   mock.patch.object(announcer_module, "is_repeat", return_value=False),
                   mock.patch.object(announcer_module.govee, "lights", None)]

        # Each patch, undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.announcer = make_announcer()

    # Outside a conversation, news plays at once
    def test_news_plays_when_not_talking(self):
        self.announcer.say("Claude needs you.", hold_for_talk=True)
        self.assertEqual(queued_texts(self.announcer), ["Claude needs you."])

    # During a conversation news waits, John's own answers don't, and the news comes after in order
    def test_news_waits_for_the_conversation(self):
        self.announcer.start_talk()
        first = self.announcer.say("Claude needs you.", hold_for_talk=True)
        self.announcer.alert("Reminder: call mom.", source="reminder")
        self.announcer.say("It's 41 degrees.", with_chime=False)
        self.assertEqual(queued_texts(self.announcer), ["It's 41 degrees."])
        self.announcer.end_talk()
        self.assertEqual(queued_texts(self.announcer), ["Claude needs you.", "Reminder: call mom."])
        self.assertFalse(first.is_set())  # Finished only once it has really been said

    # Stopping what's ringing when John is called doesn't throw away the held news
    def test_interrupt_keeps_held_news(self):
        self.announcer.speaker = mock.Mock()
        self.announcer.start_talk()
        self.announcer.say("Red Piste's done.", hold_for_talk=True)
        self.announcer.interrupt()
        self.announcer.end_talk()
        self.assertEqual(queued_texts(self.announcer), ["Red Piste's done."])

# Short sounds and WAVs played as mp3 copies the speaker plays
class PlayableSoundTests(unittest.TestCase):
    # A cache folder of its own
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        patch = mock.patch.object(announcer_module.tts, "CACHE_DIR", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    # Write a tone this many seconds long into the cache
    def write_sound(self, file_name, seconds, file_format):
        tone = 0.3 * numpy.sin(numpy.arange(int(24000 * seconds)) / 10)
        soundfile.write(os.path.join(self.folder, file_name), tone, 24000, format=file_format)

    # A short beep becomes an mp3 with silence after it, long enough for the speaker
    def test_short_wav_becomes_long_mp3(self):
        self.write_sound("sound-done.wav", 0.3, "WAV")
        file_name, content_type = announcer_module.playable_sound("sound-done.wav", "audio/wav")
        self.assertEqual((file_name, content_type), ("sound-done-speaker.mp3", "audio/mpeg"))
        seconds = soundfile.info(os.path.join(self.folder, file_name)).duration
        self.assertGreaterEqual(seconds, announcer_module.SHORTEST_SOUND_SECONDS - 0.1)

    # A long WAV still becomes an mp3, with nothing added
    def test_long_wav_becomes_mp3(self):
        self.write_sound("sound-alarm.wav", 4.0, "WAV")
        file_name, content_type = announcer_module.playable_sound("sound-alarm.wav", "audio/wav")
        self.assertEqual(content_type, "audio/mpeg")
        self.assertLess(soundfile.info(os.path.join(self.folder, file_name)).duration, 4.5)

    # A long mp3 plays as it is
    def test_long_mp3_is_kept(self):
        self.write_sound("speech-radio-long.mp3", 3.0, "MP3")
        self.assertEqual(announcer_module.playable_sound("speech-radio-long.mp3", "audio/mpeg"),
                         ("speech-radio-long.mp3", "audio/mpeg"))

    # A sound that isn't there plays as it is (the speaker then reports the trouble)
    def test_missing_sound_plays_as_it_is(self):
        self.assertEqual(announcer_module.playable_sound("nothing.wav", "audio/wav"), ("nothing.wav", "audio/wav"))

if __name__ == "__main__":
    unittest.main()

# Tests for the speaker's late errors (it reports IDLE/ERROR after playing a sound in full): the play check, the
# announcer carrying on after a failed chime or sound, alarms saying their label, and the speak tool's real result
# (run with: .venv/Scripts/python -m unittest discover tests)
import json
import threading
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import announcer as announcer_module
from nestor import john_tools
from nestor import speaker as speaker_module
from nestor import timers

# A clock that only moves when the code under test sleeps
class FakeClock:
    # Starts at zero
    def __init__(self):
        self.now = 0.0

    # The time now
    def time(self):
        return self.now

    # Sleeping moves the clock on
    def sleep(self, seconds):
        self.now += seconds

# A media controller that plays back a script of statuses, timed from the moment play_media is called
class FakeMedia:
    # script: [(seconds after play, {"session", "state", "idle", "content" ("this" or another URL), "load_failed"})]
    def __init__(self, clock, script):
        self.clock = clock
        self.script = script
        self.speaker = None
        self.started = None
        self.url = None
        self.stopped = False
        self.merged = SimpleNamespace(content_id=None, player_state="UNKNOWN", idle_reason=None,
                                      media_session_id=None)
        self.applied = 0

    # Start a play: the script runs from now
    def play_media(self, url, content_type, stream_type=None):
        self.url = url
        self.started = self.clock.time()

    # The session is always active here
    def block_until_active(self, timeout=None):
        pass

    # Stop playing
    def stop(self):
        self.stopped = True

    # The status as pychromecast would have merged it so far
    @property
    def status(self):
        # Apply every scripted message that is due, in order
        while self.applied < len(self.script) and self.clock.time() - self.started >= self.script[self.applied][0]:
            message = self.script[self.applied][1]
            self.applied += 1

            # A refused load goes to the listener; anything else is a status, merged like pychromecast does
            if "load_failed" in message:
                self.speaker.load_media_failed(1, message["load_failed"])
                continue

            # Content and session stay from earlier messages unless this one names them
            if message.get("content") == "this":
                self.merged.content_id = self.url
            elif message.get("content"):
                self.merged.content_id = message["content"]

            # A message naming a session moves the status to it
            if "session" in message:
                self.merged.media_session_id = message["session"]
            self.merged.player_state = message.get("state", self.merged.player_state)
            self.merged.idle_reason = message.get("idle")
            self.speaker.new_media_status(self.merged)
        return self.merged

# Make a Speaker without connecting to a real one
def make_speaker(clock, script):
    speaker = speaker_module.Speaker.__new__(speaker_module.Speaker)
    media = FakeMedia(clock, script)
    media.speaker = speaker
    speaker.cast = SimpleNamespace(media_controller=media)
    speaker.play_counter = 0
    speaker.interrupted = threading.Event()
    speaker.load_failed = None
    speaker.watched_url = None
    speaker.started_at = None
    return speaker

# The play check in Speaker.play_and_wait
class PlayCheckTests(unittest.TestCase):
    # Each test gets its own clock in place of the real one
    def setUp(self):
        self.clock = FakeClock()
        patcher = mock.patch.object(speaker_module, "time", SimpleNamespace(time=self.clock.time,
                                                                             sleep=self.clock.sleep))
        patcher.start()
        self.addCleanup(patcher.stop)

    # Play through a script and return the result and when it came
    def play(self, script, **options):
        speaker = make_speaker(self.clock, script)
        result = speaker.play_and_wait("http://nestor/media/x.wav", "audio/wav", **options)
        return result, self.clock.time()

    # The chime case: an error 30 ms after it starts playing is waited out for the chime's length, not a failure
    def test_error_after_start_waits_out_the_sound(self):
        script = [(0.0, {"session": 4, "state": "IDLE", "content": "this"}), (0.2, {"session": 4, "state": "PLAYING"}),
                  (0.23, {"session": 4, "state": "IDLE", "idle": "ERROR"})]
        result, ended = self.play(script, expected_seconds=1.5)
        self.assertEqual(result, "done")
        self.assertGreaterEqual(ended, 0.2 + 1.5)

    # The alarm tone case: playing and the error both land between two polls, and only the listener sees it start
    def test_start_seen_only_by_the_listener(self):
        script = [(0.0, {"session": 8, "state": "IDLE", "content": "this"}), (0.21, {"session": 8, "state": "PLAYING"}),
                  (0.23, {"session": 8, "state": "IDLE", "idle": "ERROR"})]
        result, ended = self.play(script, expected_seconds=1.0)
        self.assertEqual(result, "done")
        self.assertGreaterEqual(ended, 0.21 + 1.0)

    # Speech: an early error waits for the speech's length, and the words still count as started
    def test_error_after_start_waits_out_speech(self):
        started = []
        script = [(0.0, {"session": 6, "state": "IDLE", "content": "this"}), (0.1, {"session": 6, "state": "PLAYING"}),
                  (0.2, {"session": 6, "state": "IDLE", "idle": "ERROR"})]
        result, ended = self.play(script, length_seconds=3.0, on_start=lambda: started.append(True))
        self.assertEqual(result, "done")
        self.assertGreaterEqual(ended, 3.1)
        self.assertEqual(started, [True])

    # Speech whose error comes after it has finished is done at once
    def test_late_error_after_speech_is_done(self):
        script = [(0.0, {"session": 7, "state": "IDLE", "content": "this"}), (0.1, {"session": 7, "state": "PLAYING"}),
                  (5.0, {"session": 7, "state": "IDLE", "idle": "ERROR"})]
        result, ended = self.play(script, length_seconds=1.1)
        self.assertEqual(result, "done")
        self.assertLess(ended, 5.5)

    # An error before the sound ever played is a real failure
    def test_error_before_start_fails(self):
        script = [(0.0, {"session": 4, "state": "IDLE", "content": "this"}),
                  (0.3, {"session": 4, "state": "IDLE", "idle": "ERROR"})]
        with self.assertRaises(RuntimeError):
            self.play(script, expected_seconds=1.5)

    # A load the speaker refuses is a real failure
    def test_load_failed_fails(self):
        with self.assertRaises(RuntimeError):
            self.play([(0.0, {"load_failed": 104})], expected_seconds=1.5)

    # An error from an older session, merged onto this play's URL, isn't about this play
    def test_other_session_error_is_ignored(self):
        script = [(0.0, {"session": 5, "state": "IDLE", "content": "this"}), (0.1, {"session": 5, "state": "PLAYING"}),
                  (0.3, {"session": 4, "state": "IDLE", "idle": "ERROR"}),
                  (1.0, {"session": 5, "state": "IDLE", "idle": "FINISHED"})]
        result, ended = self.play(script)
        self.assertEqual(result, "done")
        self.assertGreaterEqual(ended, 1.0)

    # A normal play ends when the speaker says it finished
    def test_finished(self):
        script = [(0.0, {"session": 2, "state": "IDLE", "content": "this"}), (0.1, {"session": 2, "state": "PLAYING"}),
                  (2.0, {"session": 2, "state": "IDLE", "idle": "FINISHED"})]
        result, ended = self.play(script)
        self.assertEqual(result, "done")
        self.assertAlmostEqual(ended, 2.0, delta=0.15)

    # Nothing ever starting is still a failure
    def test_never_starts_fails(self):
        with self.assertRaises(RuntimeError):
            self.play([(0.0, {"session": 3, "state": "IDLE", "content": "this"})])

# A speaker that records what it plays and fails the files it's told to
class FakeSpeaker:
    # failing: file names whose play raises
    def __init__(self, failing=()):
        self.failing = failing
        self.played = []
        self.interrupted = threading.Event()

    # What it was doing before
    def snapshot(self):
        return {}

    # Put it back
    def restore(self, saved, restore_volume=False):
        pass

    # Volume changes are ignored
    def set_volume(self, volume):
        pass

    # Play a file, or fail like the speaker does when it never starts it
    def play_and_wait(self, url, content_type, expected_seconds=None, on_start=None, length_seconds=None):
        file_name = url.rsplit("/", 1)[-1]

        # The failing ones raise, the rest play
        if file_name in self.failing:
            raise RuntimeError(f"Speaker did not start playing {url}")
        self.played.append(file_name)
        return "done"

# Make an Announcer with a fake speaker, no worker threads and no real speech
def make_announcer(speaker):
    announcer = announcer_module.Announcer.__new__(announcer_module.Announcer)
    announcer.speaker = speaker
    announcer.base_url = "http://nestor"
    announcer.voice, announcer.voice_rate, announcer.voice_pitch = "voice", "+0%", "+0Hz"
    announcer.chime_file = "chime.wav"
    announcer.listeners = []
    announcer.words_playing = False
    announcer.words = {"id": 0, "spans": []}
    announcer.talk_lock = threading.Lock()
    announcer.talking = False
    announcer.talk_held = []
    return announcer

# The announcer carrying on after a failed chime or sound
class AnnouncerTests(unittest.TestCase):
    # No real speech, Spotify or file lengths
    def setUp(self):
        patches = [mock.patch.object(announcer_module.radio_voice, "speech", side_effect=lambda text, *rest:
                                     f"speech-{text.split()[0].lower()}.mp3"),
                   mock.patch.object(announcer_module.tts, "speech_spans", return_value=[]),
                   mock.patch.object(announcer_module.spotify, "duck"),
                   mock.patch.object(announcer_module.spotify, "undo_duck"),
                   mock.patch.object(announcer_module, "audio_seconds", return_value=2.0),
                   mock.patch.object(announcer_module, "playable_sound", side_effect=lambda name, kind: (name, kind))]

        # Each patch is undone after the test
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    # A chime that fails still lets the words play
    def test_failed_chime_still_speaks(self):
        speaker = FakeSpeaker(failing=("chime.wav",))
        outcomes = make_announcer(speaker).announce(["Break time, 15 minutes."])
        self.assertEqual(speaker.played, ["speech-break.mp3"])
        self.assertEqual(outcomes, [("played", None)])

    # A failed alarm tone still lets the line after it play, and each outcome is reported
    def test_failed_sound_still_plays_the_rest(self):
        speaker = FakeSpeaker(failing=("sound-alarm.wav",))
        items = [{"sound": "sound-alarm.wav", "seconds": 1.0}, "It's 3 PM. Break."]
        outcomes = make_announcer(speaker).announce(items, wants_chime=False)
        self.assertEqual(speaker.played, ["speech-it's.mp3"])
        self.assertEqual([outcome for outcome, error in outcomes], ["failed", "played"])

    # A job's result: any failure, then a cut-short job, then spoken
    def test_batch_result(self):
        self.assertEqual(announcer_module.batch_result([("played", None)], 1), ("spoken", None))
        self.assertEqual(announcer_module.batch_result([("played", None), ("failed", "no")], 2), ("failed", "no"))
        self.assertEqual(announcer_module.batch_result([("interrupted", None)], 1), ("interrupted", None))
        self.assertEqual(announcer_module.batch_result([], 1)[0], "failed")
        self.assertEqual(announcer_module.batch_result([], 0), ("spoken", None))

    # A waited-on alert reports how it really went, not just that it was queued
    def test_alert_waits_for_the_real_result(self):
        announcer = make_announcer(FakeSpeaker())
        announcer.held_lock = threading.Lock()
        announcer.quiet_hours = SimpleNamespace(is_quiet=lambda: False)

        # Speak a message whose play went the given way
        def alert_with(result):
            done = announcer_module.Done()
            done.finish(result)
            with mock.patch.object(announcer, "say", return_value=done), \
                    mock.patch.object(announcer_module, "add_to_history") as history, \
                    mock.patch.object(announcer_module.govee, "lights", None):
                status = announcer.alert("Hello", "claude", wait_seconds=1)
            return status, history.call_args[0][2]
        self.assertEqual(alert_with("failed"), ("failed", "failed"))
        self.assertEqual(alert_with("spoken"), ("spoken", "spoken"))

    # The worker's whole path: a queued message whose speech fails finishes as failed, and the next one is spoken
    def test_worker_reports_each_job(self):
        speaker = FakeSpeaker(failing=("speech-first.mp3",))
        announcer = make_announcer(speaker)
        announcer.chime_file = None
        announcer.jobs = announcer_module.queue.Queue()
        announcer.playing = announcer.speaking = False
        first = announcer.say("First message")
        second = announcer.say("Second message")
        threading.Thread(target=announcer.run, daemon=True).start()
        self.assertTrue(second.wait(5))
        self.assertEqual((first.result, second.result), ("failed", "spoken"))

# An announcer for the ringing tests: records what it's asked to play, and how each one went
class RingAnnouncer:
    # tone_result and line_results ("spoken" or "failed", in order) are how the plays go
    def __init__(self, scheduler, tone_result="spoken", line_results=("spoken",), bursts=3):
        self.scheduler = scheduler
        self.tone_result = tone_result
        self.line_results = list(line_results)
        self.bursts = bursts
        self.calls = []
        self.speaker = SimpleNamespace(volume=lambda: 0.5, set_volume=lambda volume: None)
        self.quiet_hours = SimpleNamespace(is_quiet=lambda: False)

    # A finished Done with the given result
    def finished(self, result):
        done = announcer_module.Done()
        done.finish(result, "speaker error" if result == "failed" else None)
        return done

    # The alarm tone; after enough bursts, someone says stop
    def sound(self, file_name, seconds):
        self.calls.append("tone")

        # Stop once the bursts are used up
        if self.calls.count("tone") >= self.bursts:
            self.scheduler.stop_request = "stop"
        return self.finished(self.tone_result)

    # The spoken line
    def say(self, text, with_chime=True):
        self.calls.append(text)
        return self.finished(self.line_results.pop(0) if self.line_results else "spoken")

# Alarms ringing: tone, then the label once, then tone only
class RingTests(unittest.TestCase):
    # No gaps, no real sounds, no saving
    def setUp(self):
        patches = [mock.patch.object(timers, "GAP_SECONDS", 0),
                   mock.patch.object(timers, "ensure_sound", return_value=("sound-alarm.wav", 1.0)),
                   mock.patch.object(timers, "tell_listeners")]

        # Each patch is undone after the test
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    # Ring an alarm with the given announcer setup and return what was played
    def ring(self, **options):
        scheduler = timers.TimerScheduler.__new__(timers.TimerScheduler)
        scheduler.announcer = RingAnnouncer(scheduler, **options)
        scheduler.settings = {}
        scheduler.ringing = None
        scheduler.stop_request = None
        scheduler.volume = 0.75
        scheduler.paused = threading.Event()
        scheduler.ring({"id": "a1", "kind": "alarm", "label": "15 minute break", "at": "2026-12-16T15:00:00"})
        return scheduler.announcer.calls

    # The label comes once, right after the first tone, then the tone keeps going
    def test_label_after_first_tone(self):
        calls = self.ring()
        self.assertEqual(calls[0], "tone")
        self.assertTrue(calls[1].endswith("15 minute break."))
        self.assertEqual(calls[2:], ["tone", "tone"])

    # A tone the speaker fails on still gets its label said
    def test_label_said_when_tone_fails(self):
        calls = self.ring(tone_result="failed")
        self.assertTrue(calls[1].endswith("15 minute break."))

    # A label the speaker didn't play is tried again with the next burst
    def test_failed_label_tried_again(self):
        calls = self.ring(line_results=("failed", "spoken"))
        labels = [call for call in calls if call != "tone"]
        self.assertEqual(len(labels), 2)

# The speak tool's answer
class SpeakToolTests(unittest.TestCase):
    # The tool passes on how the alert really went
    def test_speak_reports_failure(self):
        tools = john_tools.JohnTools.__new__(john_tools.JohnTools)
        tools.announcer = SimpleNamespace(alert=mock.Mock(return_value="failed"))
        reply = json.loads(tools.call("speak", {"text": "Hello"}))
        self.assertEqual(reply["status"], "failed")
        self.assertTrue(reply["note"])
        self.assertEqual(tools.announcer.alert.call_args.kwargs["wait_seconds"], john_tools.SPEAK_WAIT_SECONDS)

if __name__ == "__main__":
    unittest.main()

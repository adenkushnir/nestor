# Tests for the wall lights staying as set: John's glow and alert flashes always put the lights back, the mood player
# leaves lights a glow took to it, the glow waits until you talk, and the sunrise plays only in the morning
# (run with: .venv/Scripts/python -m unittest discover tests)
import datetime
import threading
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import govee
from nestor import john as john_module
from nestor import routines
WALL = "192.168.1.12"
# What the strip reports for a moment after a change: its old look (white at full), not what Nestor just sent
OLD_LOOK = {"onOff": 1, "brightness": 100, "color": {"r": 255, "g": 255, "b": 255}, "colorTemInKelvin": 0}

# Lights with just the wall strip, no sockets or background threads; capture() always gives the old look
def make_lights():
    lights = object.__new__(govee.GoveeLights)
    lights.devices = {WALL: {"sku": "H618C", "device": "2F:3A"}}
    lights.groups = {"wall": {"2F:3A"}}
    lights.plain_lights = ""
    lights.signal_lights = "wall"
    lights.moods = []
    lights.moods_lock = threading.RLock()
    lights.sent, lights.history, lights.strikes, lights.checked, lights.kelvins = {}, {}, {}, {}, {}
    lights.signalling, lights.released, lights.expect_off = set(), set(), set()
    lights.busy = threading.Lock()
    lights.glow_stop = threading.Event()
    lights.glowing = False
    lights.glow_restore = True
    lights.glow_fade = None
    lights.streaming = set()
    lights.stream_told = {}
    lights.stream_lock = threading.Lock()
    lights.sends = []
    lights.send = lambda ip, command, data: lights.sends.append((ip, command, data))
    lights.capture = lambda ips=None, quick=False: {ip: dict(OLD_LOOK) for ip in (ips or lights.devices)}
    return lights

class GlowAndSignalTest(unittest.TestCase):
    # Each test gets fresh lights, and the phone's refresh pings go nowhere
    def setUp(self):
        self.lights = make_lights()
        listeners_patch = mock.patch("nestor.govee.listeners", [])
        listeners_patch.start()
        self.addCleanup(listeners_patch.stop)

    # The glow never takes the strip's late report for another app: it ends by putting the old look back
    def test_glow_puts_the_wall_back(self):
        self.lights.busy.acquire()  # start_glow() holds it while the glow plays
        threading.Timer(1.0, self.lights.glow_stop.set).start()
        self.lights.glow()
        self.assertEqual(self.lights.released, set())
        restored = [data for ip, command, data in self.lights.sends if command == "colorwc"][-1]
        self.assertEqual(restored["color"], {"r": 255, "g": 255, "b": 255})
        self.assertEqual(self.lights.sends[-1], (WALL, "brightness", {"value": 100}))

    # An alert flash puts the wall back too, however the strip reports its look meanwhile
    def test_signal_puts_the_wall_back(self):
        self.lights.signal([((255, 0, 0), 100, 0.01), ((0, 0, 0), 1, 0.01)])
        self.assertEqual(self.lights.sends[-1], (WALL, "brightness", {"value": 100}))
        self.assertFalse(self.lights.busy.locked())

    # The mood player's look at a light the glow just took doesn't count against it, so the mood isn't dropped
    def test_mood_check_leaves_glow_lights_alone(self):
        self.lights.moods = [{"mood": {"name": "Ember"}, "ips": {WALL}, "started": 0.0, "flash_until": 0.0}]
        self.lights.history[WALL] = [(0.0, (14, 134, 196), 45, 0)]
        self.lights.signalling = {WALL}

        # Two looks in a row: before, that was enough to let go of the wall
        for _ in range(2):
            self.lights.check_lights({WALL})
        self.assertEqual(self.lights.strikes.get(WALL, 0), 0)
        self.assertEqual(len(self.lights.moods), 1)

    # The sunrise and goodnight fades still notice a change made in another app
    def test_fade_still_lets_go(self):
        self.lights.history[WALL] = [(0.0, (255, 140, 40), 40, 0)]
        self.lights.signalling = {WALL}

        # Two looks in a row at a wall showing something else
        for _ in range(2):
            self.lights.check_lights({WALL}, fading=True)
        self.assertEqual(self.lights.released, {WALL})

class GlowWaitsForTalkTest(unittest.TestCase):
    # A John that records these speech-detector scores, with the glow watched
    def make_john(self, chances, waiting):
        john = john_module.John.__new__(john_module.John)
        john.speech_chance = 0.4
        john.cancelled = threading.Event()
        john.announcer = SimpleNamespace(speaking=False)
        john.recorder = SimpleNamespace(read=lambda: [0])
        chance_list = iter(chances)
        john.speech = SimpleNamespace(reset_states=lambda: None, predict=lambda frame: next(chance_list))
        john.glow_waiting = waiting
        john.start_glow = mock.Mock()
        return john

    # Real talking after "Hey John" starts the glow, once
    def test_glows_once_you_talk(self):
        john = self.make_john([0.0] * 5 + [0.9] * 6 + [0.0] * 20, waiting=True)
        john.record(6)
        john.start_glow.assert_called_once()
        self.assertFalse(john.glow_waiting)

    # A blip of voice (under a quarter of a second) leaves the lights alone
    def test_a_blip_is_not_talk(self):
        john = self.make_john([0.0] * 5 + [0.9] * 2 + [0.0] * 20, waiting=True)
        john.record(6)
        john.start_glow.assert_not_called()

    # Outside a conversation (the words to stop a ringing alarm), recording never glows
    def test_no_glow_outside_a_conversation(self):
        john = self.make_john([0.9] * 10 + [0.0] * 20, waiting=False)
        john.record(6)
        john.start_glow.assert_not_called()

class MorningTest(unittest.TestCase):
    # Morning is 4 AM until noon
    def test_morning_hours(self):
        day = datetime.datetime(2026, 12, 19)
        self.assertTrue(routines.is_morning(day.replace(hour=4)))
        self.assertTrue(routines.is_morning(day.replace(hour=11, minute=59)))
        self.assertFalse(routines.is_morning(day.replace(hour=12)))
        self.assertFalse(routines.is_morning(day.replace(hour=21, minute=26)))
        self.assertFalse(routines.is_morning(day.replace(hour=3, minute=59)))

    # "Good morning" in the evening reads the day but leaves the lights; in the morning the sunrise plays
    def test_sunrise_only_in_the_morning(self):
        announcer = mock.Mock()
        fake_lights = mock.Mock()

        # Evening, then morning
        for morning, sunrises in ((False, 0), (True, 1)):
            with mock.patch("nestor.routines.govee.lights", fake_lights), \
                    mock.patch("nestor.routines.build_briefing", return_value={"text": "Good evening."}), \
                    mock.patch("nestor.routines.is_morning", return_value=morning):
                routines.start_my_day(announcer, {})
            self.assertEqual(fake_lights.sunrise.call_count, sunrises)

if __name__ == "__main__":
    unittest.main()

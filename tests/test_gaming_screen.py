# Tests for the wall's gaming screen on Nestor's side: it opens and closes like the office, John can open it by
# name, and it copies what the wall strip shows without ever changing the lights
# (run with: .venv/Scripts/python -m unittest discover tests)
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import govee
from nestor import john_tools
from nestor import strip_animation
from nestor import wall_live
from tests.test_wall_lights import WALL
from tests.test_wall_lights import make_lights
MOOD = {"name": "Test", "colors": ["red", "blue"], "effect": "steady", "brightness": 60,
        "animation": {"pattern": "gradient", "motion": "forward", "repeat": 1}}

# Lights with just the wall strip, as the wall lights tests make them, plus what strip_look reads
def strip_lights():
    lights = make_lights()
    lights.status, lights.status_times, lights.places = {}, {}, {}
    return lights

class StripLookTest(unittest.TestCase):
    # Fresh lights for each test
    def setUp(self):
        self.lights = strip_lights()

    # The commands strip_look sent: only ever "devStatus" questions
    def commands(self):
        return [command for ip, command, data in self.lights.sends]

    # Without a strip there's nothing to copy
    def test_no_strip(self):
        self.lights.devices = {"10.0.0.9": {"sku": "H6008", "device": "AA"}}
        self.assertIsNone(self.lights.strip_look())

    # A strip never heard from shows dark, and is asked what it shows
    def test_nothing_known_yet(self):
        look = self.lights.strip_look()
        self.assertEqual(look, {"on": False, "brightness": 0, "colors": ["#000000"] * 15, "animating": False})
        self.assertEqual(self.commands(), ["devStatus"])

    # What the strip said it shows (a colour set in Govee's app) is copied to all 15 segments
    def test_copies_the_strips_answer(self):
        self.lights.status[WALL] = {"onOff": 1, "brightness": 40, "color": {"r": 0, "g": 0, "b": 255},
                                    "colorTemInKelvin": 0}
        self.lights.status_times[WALL] = time.time()
        look = self.lights.strip_look()
        self.assertEqual(look, {"on": True, "brightness": 40, "colors": ["#0000ff"] * 15, "animating": False})
        self.assertEqual(self.commands(), [])  # Heard from just now: not asked again

    # White light is shown as its warm or cool colour; a strip switched off shows off
    def test_white_and_off(self):
        self.lights.status[WALL] = {"onOff": 1, "brightness": 80, "color": {"r": 0, "g": 0, "b": 0},
                                    "colorTemInKelvin": 2000}
        self.lights.status_times[WALL] = time.time()
        self.assertEqual(self.lights.strip_look()["colors"][0], govee.hex_color(govee.kelvin_color(2000)))
        self.lights.status[WALL]["onOff"] = 0
        self.assertFalse(self.lights.strip_look()["on"])

    # Nestor's own frame wins over an older answer from the strip (John's glow, a mood's colour)
    def test_newer_sent_frame_wins(self):
        self.lights.status[WALL] = {"onOff": 1, "brightness": 40, "color": {"r": 0, "g": 0, "b": 255}}
        self.lights.status_times[WALL] = time.time() - 10
        self.lights.remember_sent(WALL, (255, 0, 0), 70)
        look = self.lights.strip_look()
        self.assertEqual((look["colors"][0], look["brightness"]), ("#ff0000", 70))
        self.assertEqual(self.commands(), ["devStatus"])  # Not heard from in 10 s: asked again

    # A streaming animation gives the very frame the strip is sent now
    def test_animation_frame(self):
        started = time.time() - 2
        entry = {"mood": MOOD, "ips": {WALL}, "started": started, "flash_until": 0}
        self.lights.moods = [entry]
        self.lights.streaming = {WALL}
        now = time.time()
        look = self.lights.strip_look(now)
        frame = strip_animation.frame(MOOD["animation"], MOOD, now - started, 15)
        expected = [govee.hex_color(color) for color in frame]
        self.assertEqual(look, {"on": True, "brightness": 60, "colors": expected, "animating": True})
        self.assertEqual(self.commands(), [])

    # Copying never changes the lights: no colour, brightness, power or stream command, whatever the strip shows
    def test_never_changes_the_lights(self):
        self.lights.remember_sent(WALL, (10, 20, 30), 50)
        self.lights.strip_look(time.time() + 60)
        self.lights.moods = [{"mood": MOOD, "ips": {WALL}, "started": time.time(), "flash_until": 0}]
        self.lights.streaming = {WALL}
        self.lights.strip_look()
        self.assertTrue(set(self.commands()) <= {"devStatus"})

class GamingViewTest(unittest.TestCase):
    # The gaming screen is one of the wall's screens, opened and closed like the office
    def test_wall_view(self):
        self.assertIn("gaming", wall_live.WALL_VIEWS)
        with mock.patch("nestor.wall_live.poke"):
            self.assertEqual(wall_live.show("gaming")["view"], "gaming")
            self.assertEqual(wall_live.show("close")["view"], "close")

    # John opens it by its names
    def test_john_names_it(self):
        # Each way of saying it
        for name in ("gaming", "gaming screen", "loft", "gaming loft"):
            self.assertEqual(john_tools.WALL_SCREENS[name], "gaming")

    # The wall reads the strip's look from Nestor; without lights it says there's none
    def test_strip_endpoint(self):
        from nestor import server
        with mock.patch("nestor.server.load_secrets", return_value={}):  # no train account: nothing goes online
            app = server.create_app(SimpleNamespace(listeners=[]), {})
        client = app.test_client()
        lights = strip_lights()
        lights.status[WALL] = {"onOff": 1, "brightness": 55, "color": {"r": 0, "g": 255, "b": 0}}
        lights.status_times[WALL] = time.time()
        with mock.patch("nestor.govee.lights", lights):
            reply = client.get("/lights/strip").get_json()
        self.assertEqual((reply["on"], reply["brightness"], reply["colors"][7]), (True, 55, "#00ff00"))
        with mock.patch("nestor.govee.lights", None):
            self.assertEqual(client.get("/lights/strip").get_json(), {"found": False})

class GamingClipsTest(unittest.TestCase):
    # The wall lists the GIFs in data/gaming-clips/ (only clip files) and loads each one; no folder means no clips
    def test_clips(self):
        from nestor import server
        with mock.patch("nestor.server.load_secrets", return_value={}):  # no train account: nothing goes online
            app = server.create_app(SimpleNamespace(listeners=[]), {})
        client = app.test_client()
        with tempfile.TemporaryDirectory() as folder:
            # Two clips and a stray note
            for name, data in (("b.webp", b"RIFF"), ("a.gif", b"GIF89a"), ("notes.txt", b"hi")):
                with open(os.path.join(folder, name), "wb") as file:
                    file.write(data)
            with mock.patch("nestor.server.GAMING_CLIPS_DIR", folder):
                self.assertEqual(client.get("/gaming/clips").get_json(), {"clips": ["a.gif", "b.webp"]})
                self.assertEqual(client.get("/gaming/clips/a.gif").data, b"GIF89a")
            with mock.patch("nestor.server.GAMING_CLIPS_DIR", os.path.join(folder, "missing")):
                self.assertEqual(client.get("/gaming/clips").get_json(), {"clips": []})

if __name__ == "__main__":
    unittest.main()

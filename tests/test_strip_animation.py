# Tests for the wall strip's segment animations: checking the format, drawing frames, and streaming them to a strip
# (run with: .venv/Scripts/python -m unittest discover tests)
import base64
import json
import unittest
from unittest import mock
from nestor import govee
from nestor import strip_animation
STRIP = "10.0.0.2"  # Made-up addresses and ids for a strip and a bulb
BULB = "10.0.0.3"
MOOD = {"name": "Test", "colors": ["red", "blue"], "effect": "drift", "speed": "medium", "brightness": 80}
EXAMPLES = [
    {"pattern": "band", "width": 0.25, "softness": 0.6, "motion": "bounce"},
    {"pattern": "gradient", "motion": "forward", "repeat": 1},
    {"pattern": "blocks", "size": 2, "motion": "forward"},
    {"pattern": "fill", "motion": "fill-empty", "from": "top", "spread": "both"},
    {"pattern": "sparkle", "density": 0.12, "background": "#0a0a40"},
    {"pattern": "comet", "tail": 0.4, "motion": "forward"},
    {"pattern": "ripple", "from": "top"},
    {"pattern": "wave", "waves": 1, "motion": "back", "cycle": 6},
    {"pattern": "frames", "fade": True, "loop": True, "frames": [
        {"colors": ["dark"], "seconds": 0.5}, {"colors": ["dark", "c1", "dark"], "seconds": 0.12},
        {"colors": {"1-5": "c1", "11-15": "c2"}, "seconds": 0.2}]},
    {"layers": [{"pattern": "gradient", "motion": "back", "repeat": 2},
                {"pattern": "sparkle", "density": 0.06, "colors": ["white"], "background": "none"}]}]

# The checks on the animation format
class CheckAnimationTests(unittest.TestCase):
    # Every example is accepted, as written and as JSON text
    def test_examples_pass(self):
        # Each example
        for example in EXAMPLES:
            self.assertEqual(strip_animation.check_animation(example), example)
            self.assertEqual(strip_animation.check_animation(json.dumps(example)), example)

    # Mistakes are refused with a message saying what's wrong
    def test_mistakes_are_refused(self):
        mistakes = {"{not json": "valid JSON", '["band"]': "one piece",
                    '{"pattern": "spin"}': "pattern", '{"pattern": "band", "speed": 2}': "doesn't have speed",
                    '{"pattern": "band", "motion": "sideways"}': "motion", '{"pattern": "band", "width": 2}': "width",
                    '{"pattern": "blocks", "size": 1.5}': "whole number", '{"pattern": "band", "colors": ["mauve"]}':
                    "unknown colour", '{"pattern": "ripple", "from": "ceiling"}': "unknown place",
                    '{"pattern": "frames", "frames": []}': "1 to", '{"pattern": "frames", "frames": [{"colors": '
                    '{"9-3": "red"}}]}': "low to high", '{"layers": [{"pattern": "wave"}], "pattern": "band"}':
                    "only key", json.dumps({"layers": [{"pattern": "wave"}] * 5}): "1 to 4",
                    '{"pattern": "frames", "frames": [{"colors": ["red"]}], "loop": "yes"}': "true or false"}

        # Each mistake and the words its message should have
        for text, words in mistakes.items():
            # It's refused, saying why
            with self.assertRaises(ValueError) as caught:
                strip_animation.check_animation(text)
            self.assertIn(words, str(caught.exception), text)

    # Places come from the config when it names its own
    def test_own_places(self):
        strip_animation.check_animation({"pattern": "ripple", "from": "door"}, {"door": 4})
        self.assertEqual(strip_animation.place_index("door", 15, {"door": 4}), 3)
        self.assertEqual(strip_animation.place_index("end", 15, {}), 14)
        self.assertEqual(strip_animation.place_index(40, 15, {}), 14)

# Drawing frames
class FrameTests(unittest.TestCase):
    # Every example gives one colour per segment at any moment
    def test_examples_draw(self):
        # Each example at a few moments
        for example in EXAMPLES:
            # Each moment
            for t in (0, 0.33, 2.5, 17.9):
                colors = strip_animation.frame(example, MOOD, t, 15)
                self.assertEqual(len(colors), 15)
                self.assertTrue(all(len(color) == 3 and all(0 <= part <= 255 for part in color) for color in colors))

    # c1 and c2 are the mood's colours; dark is off
    def test_mood_colours(self):
        colors = strip_animation.frame({"pattern": "frames", "frames": [{"colors": ["c1", "c2", "dark"]}]}, MOOD, 0, 15)
        self.assertEqual(colors[:5], [govee.NAMED_COLORS["red"]] * 5)
        self.assertEqual(colors[5:10], [govee.NAMED_COLORS["blue"]] * 5)
        self.assertEqual(colors[10:], [(0, 0, 0)] * 5)

    # Ranges colour their segments; the rest are dark
    def test_ranges(self):
        colors = strip_animation.frame({"pattern": "frames", "frames": [{"colors": {"2-3": "white", "15": "c2"}}]},
                                       MOOD, 0, 15)
        self.assertEqual(colors[1:3], [(255, 255, 255)] * 2)
        self.assertEqual(colors[14], govee.NAMED_COLORS["blue"])
        self.assertEqual(colors.count((0, 0, 0)), 12)

    # A band moving forward wraps round: past the last segment it lights the first too, with no gap
    def test_band_wraps(self):
        colors = strip_animation.frame({"pattern": "band", "width": 0.2, "softness": 0, "colors": ["white"]},
                                       MOOD, 4 * 14.5 / 15, 15)
        self.assertEqual(colors[14], (255, 255, 255))
        self.assertEqual(colors[0], (255, 255, 255))
        self.assertEqual(colors[7], (0, 0, 0))

    # The mood's speed stretches the timing: slow at 2 seconds is medium at 1
    def test_speed(self):
        slow = dict(MOOD, speed="slow")
        self.assertEqual(strip_animation.frame({"pattern": "wave"}, slow, 2.0, 15),
                         strip_animation.frame({"pattern": "wave"}, MOOD, 1.0, 15))

    # Blocks of two alternate the colours, then march on a step
    def test_blocks(self):
        red, blue = govee.NAMED_COLORS["red"], govee.NAMED_COLORS["blue"]
        self.assertEqual(strip_animation.frame({"pattern": "blocks"}, MOOD, 0, 15)[:4], [red, red, blue, blue])
        self.assertEqual(strip_animation.frame({"pattern": "blocks"}, MOOD, 0.6, 15)[:4], [blue, red, red, blue])

    # A frame that doesn't loop holds its last frame
    def test_frames_hold(self):
        animation = {"pattern": "frames", "loop": False, "frames": [{"colors": ["red"], "seconds": 1},
                                                                    {"colors": ["blue"], "seconds": 1}]}
        self.assertEqual(strip_animation.frame(animation, MOOD, 50, 15)[0], govee.NAMED_COLORS["blue"])

    # A layer with no background lets the one below show where it's dark
    def test_layers(self):
        under = {"pattern": "frames", "frames": [{"colors": ["green"]}]}
        over = {"pattern": "comet", "colors": ["white"], "background": "none"}
        colors = strip_animation.frame({"layers": [under, over]}, MOOD, 0.1, 15)
        self.assertIn(govee.NAMED_COLORS["green"], colors)
        self.assertNotIn((0, 0, 0), colors)

# The packets for the strip's fast stream
class PacketTests(unittest.TestCase):
    # Switching on and off: the packets that worked on the real strip
    def test_switch(self):
        self.assertEqual(govee.razer_packet(0xB1, [1]), "uwABsQEK")
        self.assertEqual(govee.razer_packet(0xB1, [0]), "uwABsQAL")

    # A colour frame: header, length, command, colours, and an XOR of every byte that comes to 0 with it
    def test_frame(self):
        raw = base64.b64decode(govee.razer_packet(0xB0, [0, 2, 255, 0, 0, 0, 0, 255]))
        self.assertEqual(list(raw[:4]), [0xBB, 0x00, 8, 0xB0])
        checksum = 0

        # Each byte, the checksum too
        for byte in raw:
            checksum ^= byte
        self.assertEqual(checksum, 0)

# Streaming from GoveeLights, with a pretend network
class StreamTests(unittest.TestCase):
    # Lights with a strip and a bulb, no real sockets or background threads
    def setUp(self):
        patches = [mock.patch("nestor.govee.socket.socket"), mock.patch("nestor.govee.threading.Thread"),
                   mock.patch("nestor.govee.read_json", return_value={})]

        # Each patch, undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.lights = govee.GoveeLights({"wall": ["strip-id"], "living room": ["bulb-id"]}, "living room", "wall")
        self.lights.devices = {STRIP: {"sku": "H618C", "device": "strip-id"}, BULB: {"sku": "H6006", "device": "bulb-id"}}

    # What was sent since the last call: (address, command, data)
    def sent(self):
        calls = self.lights.socket.sendto.call_args_list
        self.lights.socket.sendto.reset_mock()
        messages = [(call.args[1][0], json.loads(call.args[0])["msg"]) for call in calls]
        return [(address, message["cmd"], message["data"]) for address, message in messages]

    # An animated mood streams to the strip only; the bulb plays the effect
    def test_strip_streams_bulb_plays_effect(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "band"}), "both")
        started = self.sent()
        self.assertTrue(any(ip == BULB and command == "colorwc" for ip, command, _ in started))
        self.assertFalse(any(ip == STRIP and command == "colorwc" for ip, command, _ in started))
        self.lights.stream_frame(self.lights.moods[0]["started"] + 1, set())
        streamed = self.sent()
        razer = [base64.b64decode(data["pt"]) for ip, command, data in streamed if command == "razer"]
        self.assertTrue(all(ip == STRIP for ip, command, _ in streamed))
        self.assertEqual(razer[0][3:5], bytes([0xB1, 1]))
        self.assertEqual(razer[1][3], 0xB0)
        self.assertEqual(razer[1][5], 15)
        self.assertIn(STRIP, self.lights.streaming)

    # A strip whose stream just started isn't checked for changes from other apps until it has settled (it reports
    # its old look for a moment)
    def test_settles_before_checks(self):
        self.lights.strikes[STRIP] = 1
        self.lights.set_mood(dict(MOOD, animation={"pattern": "band"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.assertNotIn(STRIP, self.lights.strikes)
        self.assertGreater(self.lights.checked[STRIP] - govee.time.time(), govee.STREAM_SETTLE_SECONDS - 1)

    # A streaming strip is told again to take the stream now and then, in case it dropped out of it
    def test_stream_told_again(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "band"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.sent()
        self.lights.stream_frame(self.lights.moods[0]["started"] + 0.05, set())
        commands = [base64.b64decode(data["pt"])[3] for _, command, data in self.sent() if command == "razer"]
        self.assertEqual(commands, [0xB0])
        self.lights.stream_told[STRIP] -= govee.STREAM_REPEAT_SECONDS
        self.lights.stream_frame(self.lights.moods[0]["started"] + 0.1, set())
        commands = [base64.b64decode(data["pt"])[3] for _, command, data in self.sent() if command == "razer"]
        self.assertEqual(commands, [0xB1, 0xB0])

    # A stray white reading that doesn't match isn't remembered, so the strip's own look still matches afterwards
    def test_stray_white_not_remembered(self):
        self.lights.remember_sent(STRIP, (232, 131, 74), 85)
        shown = {"onOff": 1, "brightness": 85, "color": {"r": 232, "g": 131, "b": 74}, "colorTemInKelvin": 0}
        stray = dict(shown, color={"r": 255, "g": 90, "b": 0}, colorTemInKelvin=2700)
        self.assertFalse(self.lights.matches_sent(STRIP, stray))
        self.assertTrue(self.lights.matches_sent(STRIP, shown))
        self.assertTrue(self.lights.matches_sent(STRIP, shown))

    # Leaving the mood (a plain colour) switches the stream off
    def test_leaving_stops_stream(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "wave"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.sent()
        self.lights.set_lights(color=(0, 0, 255), which="the wall")
        razer = [base64.b64decode(data["pt"]) for _, command, data in self.sent() if command == "razer"]
        self.assertEqual(razer[0][3:5], bytes([0xB1, 0]))
        self.assertNotIn(STRIP, self.lights.streaming)

    # A signal pauses the stream, and it starts again once the strip is handed back
    def test_signal_pauses(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "wave"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.lights.take({STRIP})
        self.assertNotIn(STRIP, self.lights.streaming)
        self.sent()
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.assertEqual(self.sent(), [])
        self.lights.hand_back({STRIP})
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        self.assertIn(STRIP, self.lights.streaming)

    # A tweak can take the animation away, and the strip goes back to the effect
    def test_adjust_removes_animation(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "wave"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())
        mood = self.lights.adjust_mood({"animation": None}, "the wall")
        self.assertNotIn("animation", mood)
        self.assertEqual(self.lights.animated_lights(), {})
        self.assertNotIn(STRIP, self.lights.streaming)

    # Lights status says which light is a strip and whether it's animating
    def test_describe(self):
        self.lights.set_mood(dict(MOOD, animation={"pattern": "wave"}), "the wall")
        self.lights.stream_frame(self.lights.moods[0]["started"], set())

        # No light answers in the test, so only the strip's own facts are looked at
        with mock.patch.object(self.lights, "capture", return_value={}):
            described = {light["model"]: light for light in self.lights.describe()["lights"]}
        self.assertEqual(described["H618C"]["segments"], 15)
        self.assertTrue(described["H618C"]["animating"])
        self.assertNotIn("segments", described["H6006"])

if __name__ == "__main__":
    unittest.main()

# Tests for the microphone mute: it's kept through restarts, tells the wall, stops "Hey John" waking him, and is
# switched from the wall, the phone and Claude (run with: .venv/Scripts/python -m unittest discover tests)
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import john as john_module
from nestor import john_tools
from nestor import mic_mute
from tests.test_word_spotting import FakeSpotter
from tests.test_word_spotting import make_john

class MicMuteTest(unittest.TestCase):
    # Each test saves the mute in its own folder, starts unmuted and has its own listeners
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "mic_mute.json")
        self.told = []
        patches = [mock.patch("nestor.mic_mute.MUTE_PATH", self.path), mock.patch("nestor.mic_mute.is_muted", False),
                   mock.patch("nestor.mic_mute.listeners", [lambda: self.told.append("changed")])]

        # Every patch is undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # Muting is saved (so a restart keeps it), logged and told once; the same again changes nothing
    def test_saved_and_told_once(self):
        with self.assertLogs("nestor.mic_mute", level="INFO") as logged:
            self.assertTrue(mic_mute.set_muted(True, "the wall"))
        mic_mute.set_muted(True, "the wall")
        self.assertTrue(mic_mute.muted())
        with open(self.path, encoding="utf-8") as saved:
            self.assertEqual(json.load(saved), {"muted": True})
        self.assertEqual(self.told, ["changed"])
        self.assertIn("Hey John muted from the wall", logged.output[0])

    # While muted, a clear "Hey John" doesn't wake him; unmuted, it does
    def test_muted_john_never_wakes(self):
        mic_mute.set_muted(True, "Claude")
        john = make_john(FakeSpotter([(True, "hey john")]), [True])
        john.first_words = None
        self.assertFalse(john.heard_wake_word([0] * 1280, []))
        mic_mute.set_muted(False, "Claude")
        self.assertTrue(john.heard_wake_word([0] * 1280, []))

    # Claude's mute_john tool switches it and says how it is now
    def test_claude_tool(self):
        tools = object.__new__(john_tools.JohnTools)
        self.assertEqual(json.loads(tools.call("mute_john", {"muted": True})), {"muted": True})
        self.assertTrue(mic_mute.muted())
        names = [tool["name"] for tool in john_tools.connector_tool_definitions()]
        self.assertIn("mute_john", names)
        self.assertNotIn("mute_john", [tool["name"] for tool in john_tools.tool_definitions()])

    # Muting from the wall or the phone ends a conversation he's in; unmuting leaves him be
    def test_mute_ends_conversation(self):
        from nestor import server
        stopped = []
        current = SimpleNamespace(cancel=lambda: stopped.append("stopped"))
        with mock.patch("nestor.server.load_secrets", return_value={}):  # no train account: nothing goes online
            app = server.create_app(SimpleNamespace(listeners=[]), {})
        with mock.patch("nestor.john.current", current):
            client = app.test_client()
            self.assertEqual(client.post("/john/mute", json={"muted": True}).get_json(), {"muted": True})
            self.assertEqual(stopped, ["stopped"])
            self.assertEqual(client.post("/john/mute", json={"muted": False}).get_json(), {"muted": False})
            self.assertEqual(stopped, ["stopped"])

if __name__ == "__main__":
    unittest.main()

# Tests for Datebook's moods: the phone's refresh pings, renaming a saved mood, and the mood chat's replies
# (run with: .venv/Scripts/python -m unittest discover tests)
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import datebook
from nestor import govee
from nestor import john_tools
from nestor import mood_chat
MOOD = {"name": "Ember Lounge", "colors": ["#ff7a2e", "#7a1e5a"], "effect": "drift", "speed": "slow",
        "brightness": 55}

# The refresh pings queued for the phone
class RefreshTests(unittest.TestCase):
    # Each test starts with an empty queue
    def setUp(self):
        datebook.pending_actions.clear()
        self.addCleanup(datebook.pending_actions.clear)

    # A run of changes is one ping per kind
    def test_refresh_merges(self):
        datebook.ping("lights")
        datebook.ping("lights")
        datebook.ping("moods")
        kinds = [action["item"] for action in datebook.pending_actions]
        self.assertEqual(sorted(kinds), ["lights", "moods"])

    # Only known kinds are refreshed, and a bad ping never raises
    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            datebook.add_action("refresh", "weather")
        datebook.ping("weather")
        self.assertEqual(datebook.pending_actions, [])

    # Refreshes never touch the queue file
    def test_not_saved(self):
        with mock.patch("nestor.datebook.save_queue") as save_queue:
            datebook.ping("moods")
        save_queue.assert_not_called()

# Saved moods: renaming, and telling listeners about changes
class SavedMoodTests(unittest.TestCase):
    # Each test gets its own moods file and a listener that records what it's told
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path_patch = mock.patch("nestor.govee.MOODS_PATH", os.path.join(folder.name, "moods.json"))
        path_patch.start()
        self.addCleanup(path_patch.stop)
        self.told = []
        listeners_patch = mock.patch("nestor.govee.listeners", [self.told.append])
        listeners_patch.start()
        self.addCleanup(listeners_patch.stop)

    # Saving, renaming, changing and deleting each tell the phone the moods changed
    def test_changes_tell(self):
        govee.save_mood(MOOD, "Ember Lounge")
        govee.rename_mood("ember", "Ember Den")
        govee.set_ask_colors("Ember Den", True)
        govee.delete_mood("Ember Den")
        self.assertEqual(self.told, ["moods"] * 4)

    # A renamed mood keeps its look; a taken or empty name is refused
    def test_rename(self):
        govee.save_mood(MOOD, "Ember Lounge")
        govee.save_mood(dict(MOOD, name="Blue Hour"), "Blue Hour")
        renamed = govee.rename_mood("Ember Lounge", "Ember Den")
        self.assertEqual((renamed["name"], renamed["colors"]), ("Ember Den", MOOD["colors"]))
        self.assertEqual([mood["name"] for mood in govee.read_moods()], ["Ember Den", "Blue Hour"])

        # Each bad rename
        for old, new in (("Ember Den", "blue hour"), ("Ember Den", " "), ("Nothing", "New")):
            with self.assertRaises(ValueError):
                govee.rename_mood(old, new)

    # Case changes of its own name are fine
    def test_rename_case(self):
        govee.save_mood(MOOD, "Ember Lounge")
        self.assertEqual(govee.rename_mood("Ember Lounge", "EMBER LOUNGE")["name"], "EMBER LOUNGE")

    # A listener that fails doesn't stop the save
    def test_listener_failure(self):
        with mock.patch("nestor.govee.listeners", [mock.Mock(side_effect=RuntimeError("phone away"))]):
            self.assertEqual(govee.save_mood(MOOD, "Ember Lounge")["name"], "Ember Lounge")

# The mood chat's reply reading and its tools
class MoodChatTests(unittest.TestCase):
    # A response with these text blocks
    def response(self, *texts):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text) for text in texts])

    # JSON replies are read, with at most four choices and blanks dropped
    def test_read_reply(self):
        reply = mood_chat.read_reply(self.response(json.dumps(
            {"reply": "What's it for?", "choices": ["Movie night", " ", "Dinner", "Reading", "Party", "Sleep"],
             "done": False})))
        self.assertEqual(reply, {"reply": "What's it for?", "choices": ["Movie night", "Dinner", "Reading", "Party"],
                                 "done": False})

    # Plain words still come through as the reply
    def test_plain_reply(self):
        self.assertEqual(mood_chat.read_reply(self.response("Here you go.")),
                         {"reply": "Here you go.", "choices": [], "done": False})

    # Looks go to the designer's lights unless Claude names others, a save is noted, and a failing tool becomes an
    # error result
    def test_run_tool_lights(self):
        chat = mood_chat.MoodChat.__new__(mood_chat.MoodChat)
        chat.tools = mock.Mock()
        chat.tools.call.return_value = '{"showing": "Ember Lounge"}'
        state = {"lights": "wall", "saved": ""}
        unnamed = SimpleNamespace(id="t1", name="preview_mood", input=dict(MOOD, lights=""))
        result = chat.run_tool(unnamed, state)
        self.assertEqual(chat.tools.call.call_args[0][1]["lights"], "wall")
        self.assertEqual(result["content"], '{"showing": "Ember Lounge"}')
        named = SimpleNamespace(id="t2", name="set_lights", input={"lights": "living room", "power": "off"})
        chat.run_tool(named, state)
        self.assertEqual(chat.tools.call.call_args[0][1]["lights"], "living room")
        chat.run_tool(SimpleNamespace(id="t3", name="save_mood", input={"name": "Ember Den", "lights": ""}), state)
        self.assertEqual(state["saved"], "Ember Den")
        chat.tools.call.side_effect = ValueError("no lights")
        self.assertTrue(chat.run_tool(unnamed, state)["is_error"])

    # The chat has every light tool Claude Desktop has
    def test_every_light_tool(self):
        connector = {tool["name"] for tool in john_tools.connector_tool_definitions()}
        lights = {"set_lights", "preview_mood", "adjust_mood", "save_mood", "list_moods", "lights_status", "use_mood",
                  "mood_asks_colors", "delete_mood", "rename_mood"}
        self.assertTrue(lights <= connector)
        self.assertEqual(set(mood_chat.CHAT_TOOLS), lights)

    # Chats are kept by id; an unknown id starts a new one
    def test_chat_ids(self):
        chat = mood_chat.MoodChat.__new__(mood_chat.MoodChat)
        chat.chats = {}
        chat.lock = mock.MagicMock()
        first = chat.chat("", "wall")
        self.assertIs(chat.chat(first["id"], ""), first)
        self.assertEqual(first["lights"], "wall")
        self.assertIsNot(chat.chat("gone", "wall"), first)

if __name__ == "__main__":
    unittest.main()

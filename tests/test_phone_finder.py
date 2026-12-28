# Tests for "Hey John, where is my phone?": the ways the phone is asked to ring, what goes to Google, and what John is
# told when it can't be reached (run with: .venv/Scripts/python -m unittest discover tests)
import datetime
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from nestor import datebook
from nestor import john_tools
from nestor import phone_finder

class PhoneFinderTest(unittest.TestCase):
    # Each test has its own data folder, an empty queue and a phone that's away
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.key_path = os.path.join(folder.name, "firebase_key.json")
        self.push_path = os.path.join(folder.name, "push.json")
        patches = [mock.patch("nestor.phone_finder.KEY_PATH", self.key_path),
                   mock.patch("nestor.phone_finder.PUSH_PATH", self.push_path),
                   mock.patch("nestor.datebook.QUEUE_PATH", os.path.join(folder.name, "queue.json")),
                   mock.patch("nestor.datebook.last_seen", None), mock.patch("nestor.datebook.pending_actions", [])]

        # Every patch is undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # Set up Firebase with a made-up key and phone address; returns the key's public half
    def set_up_push(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
        with open(self.key_path, "w", encoding="utf-8") as key_file:
            json.dump({"project_id": "demo", "client_email": "nestor@demo.test", "private_key": private}, key_file)
        phone_finder.save_push_token("phone-address")
        return key.public_key()

    # On Nestor's Wi-Fi the phone rings without Firebase, through John's tool
    def test_rings_over_wifi(self):
        datebook.last_seen = datetime.datetime.now()
        tools = object.__new__(john_tools.JohnTools)
        answer = json.loads(tools.call("find_my_phone", {}))
        self.assertEqual(answer["through"], ["wifi"])
        self.assertEqual([action["action"] for action in datebook.take_actions(0)], ["ring"])

    # Away, it goes through Google: signed in with the key, urgent, and dropped if it can't arrive in time
    def test_rings_through_google(self):
        public_key = self.set_up_push()
        sent = []

        # Stands in for Google: gives a token, then takes the message
        def google(url, body, headers):
            sent.append((url, body, headers))
            return {"access_token": "short-lived"}
        with mock.patch("nestor.phone_finder.post", google):
            answer = phone_finder.ring()
        self.assertEqual(answer["through"], ["internet"])
        self.assertEqual(datebook.pending_actions, [])
        claim = jwt.decode(sent[0][1].decode().split("assertion=")[1], public_key, algorithms=["RS256"],
                           audience=phone_finder.TOKEN_URL)
        self.assertEqual(claim["scope"], phone_finder.SCOPE)
        self.assertIn("/projects/demo/", sent[1][0])
        self.assertEqual(sent[1][2]["Authorization"], "Bearer short-lived")
        message = json.loads(sent[1][1])["message"]
        self.assertEqual((message["token"], message["data"]["action"]), ("phone-address", "ring"))
        self.assertEqual(message["android"], {"priority": "high", "ttl": "120s"})

    # Both ways carry the same id, so the phone can tell it's one request
    def test_both_ways_share_an_id(self):
        self.set_up_push()
        datebook.last_seen = datetime.datetime.now()
        with mock.patch("nestor.phone_finder.push", return_value="") as push:
            self.assertEqual(phone_finder.ring()["through"], ["wifi", "internet"])
        self.assertEqual(datebook.take_actions(0)[0]["item"], push.call_args.args[0])

    # With no way to reach it, John hears why
    def test_no_way_to_reach_it(self):
        with self.assertRaisesRegex(ValueError, "isn't on Nestor's Wi-Fi .*isn't set up yet"):
            phone_finder.ring()

    # An address Google no longer knows is forgotten
    def test_old_address_is_forgotten(self):
        self.set_up_push()
        gone = urllib.error.HTTPError("https://fcm", 404, "gone", {}, io.BytesIO(b""))
        with mock.patch("nestor.phone_finder.access_token", return_value="t"), \
                mock.patch("nestor.phone_finder.post", side_effect=gone):
            self.assertIn("run out", phone_finder.push("abc"))
        self.assertIn("hasn't told Nestor", phone_finder.push("abc"))

    # A request the phone didn't collect within a minute is dropped, so it never rings later
    def test_late_ring_is_dropped(self):
        now = datetime.datetime.now()
        datebook.add_action("ring", "abc", now=now - datetime.timedelta(seconds=90))
        datebook.add_action("add", 4, now=now - datetime.timedelta(seconds=90))
        self.assertEqual([action["action"] for action in datebook.take_actions(0, now=now)], ["add"])

if __name__ == "__main__":
    unittest.main()

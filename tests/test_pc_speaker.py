# Tests for the PC standing in for the board away from home: the PC's speakers when the Google speaker isn't there
import unittest
from unittest import mock
from nestor import service

# connect_speaker: the Google speaker when it's found; the PC's speakers only on Windows when it isn't
class ConnectSpeakerTest(unittest.TestCase):
    # A speaker that's found is used as it is
    def test_google_speaker_found(self):
        with mock.patch.object(service, "Speaker", return_value="google speaker"):
            self.assertEqual(service.connect_speaker({}), "google speaker")

    # On Windows a missing speaker means the PC's own speakers
    def test_pc_falls_back(self):
        with mock.patch.object(service, "Speaker", side_effect=RuntimeError("Speaker 'x' not found.")), \
                mock.patch.object(service.os, "name", "nt"), \
                mock.patch("nestor.demo.local_speaker.LocalSpeaker", return_value="pc speakers"):
            self.assertEqual(service.connect_speaker({}), "pc speakers")

    # On the board (Linux) the error stands, so its service starts Nestor again
    def test_board_keeps_the_error(self):
        with mock.patch.object(service, "Speaker", side_effect=RuntimeError("Speaker 'x' not found.")), \
                mock.patch.object(service.os, "name", "posix"):
            with self.assertRaises(RuntimeError):
                service.connect_speaker({})

# lan_ip: the PC's own address, or this computer only when there's no network
class LanIpTest(unittest.TestCase):
    # No network at all still gives an address Nestor can serve on
    def test_offline(self):
        with mock.patch.object(service, "lan_ip_towards", side_effect=OSError("no route")):
            self.assertEqual(service.lan_ip(), "127.0.0.1")

if __name__ == "__main__":
    unittest.main()

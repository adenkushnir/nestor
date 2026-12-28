# Tests for Nestor changing Wi-Fi: it's announced again at the new address, and its audio is served from there
import unittest
from types import SimpleNamespace
from unittest import mock
from nestor import discovery
from nestor.service import Service

class AddressChangeTest(unittest.TestCase):
    # Each test watches a made-up address with a stand-in for the announcement
    def setUp(self):
        self.address = "10.0.0.67"
        self.made = []
        self.moves = []
        patches = [mock.patch.object(discovery, "Advertiser", self.announce),
                   mock.patch.object(discovery, "CHECK_SECONDS", 999)]

        # Every patch is undone after the test
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.watcher = discovery.AddressWatcher(self.find_ip, 8765, self.moves.append)
        self.addCleanup(self.watcher.stop)

    # The address now, or an error when it's None (no network)
    def find_ip(self):
        # No network
        if self.address is None:
            raise OSError("no network")
        return self.address

    # Stands in for an announcement
    def announce(self, ip, port):
        self.made.append(mock.Mock(ip=ip, port=port))
        return self.made[-1]

    # Announced once at the start, and not again while the address stays
    def test_same_address(self):
        self.watcher.check()
        self.assertEqual([made.ip for made in self.made], ["10.0.0.67"])
        self.assertEqual(self.moves, [])

    # A new Wi-Fi: no network for a moment, then the old announcement goes (even when that fails) and a new one is made
    def test_new_address(self):
        self.made[0].stop.side_effect = OSError("network gone")

        # Offline, then only this computer
        for self.address in (None, "127.0.0.1"):
            self.watcher.check()
        self.assertEqual(len(self.made), 1)
        self.address = "192.168.1.84"
        self.watcher.check()
        self.made[0].stop.assert_called_once()
        self.assertEqual([made.ip for made in self.made], ["10.0.0.67", "192.168.1.84"])
        self.assertEqual(self.moves, ["192.168.1.84"])

    # The network goes and comes back at the same address (the laptop slept): announced again, but nothing has moved
    def test_back_at_the_same_address(self):
        self.address = None
        self.watcher.check()
        self.address = "10.0.0.67"
        self.watcher.check()
        self.assertEqual([made.ip for made in self.made], ["10.0.0.67", "10.0.0.67"])
        self.assertEqual(self.moves, [])

    # An announcement that fails is tried again at the next check
    def test_failed_announcement(self):
        self.address = "192.168.1.84"
        with mock.patch.object(discovery, "Advertiser", side_effect=OSError("not ready")):
            self.watcher.check()
        self.watcher.check()
        self.assertEqual(self.made[-1].ip, "192.168.1.84")
        self.assertEqual(self.moves, ["192.168.1.84"])

    # The speaker is told to fetch its audio from the new address
    def test_audio_address(self):
        service = object.__new__(Service)
        service.announcer = SimpleNamespace(base_url="http://10.0.0.67:8765")
        service.web_server = SimpleNamespace(server_port=8765)
        service.moved("192.168.1.84")
        self.assertEqual(service.announcer.base_url, "http://192.168.1.84:8765")

if __name__ == "__main__":
    unittest.main()

# Announces Nestor on the home Wi-Fi (mDNS, service type _nestor._tcp), so the Datebook phone app finds it with no
# address to type, and keeps finding it after Nestor moves from the PC to the Tinker Board or changes Wi-Fi
import logging
import socket
import threading
from zeroconf import ServiceInfo
from zeroconf import Zeroconf
SERVICE_TYPE = "_nestor._tcp.local."
SERVICE_NAME = f"Nestor.{SERVICE_TYPE}"
CHECK_SECONDS = 15  # How often the address is checked, for a laptop that changes Wi-Fi
log = logging.getLogger(__name__)

# Keeps Nestor's announcement up while the service runs
class Advertiser:
    # Start announcing Nestor's web server at this LAN address and port
    def __init__(self, ip, port):
        self.zeroconf = Zeroconf(interfaces=[ip])
        self.info = ServiceInfo(SERVICE_TYPE, SERVICE_NAME, addresses=[socket.inet_aton(ip)], port=port,
                                properties={"version": "1"}, server=f"nestor-{socket.gethostname().lower()}.local.")
        self.zeroconf.register_service(self.info, allow_name_change=True)
        log.info("Announcing Nestor on the network as %s", self.info.name)

    # Take the announcement down and close the network connection
    def stop(self):
        self.zeroconf.unregister_service(self.info)
        self.zeroconf.close()

# Announces Nestor at its address now, and again at the new one whenever that changes (the laptop joined another Wi-Fi)
class AddressWatcher:
    # find_ip gives the address now; moved is called with a new one after the first
    def __init__(self, find_ip, port, moved):
        self.find_ip = find_ip
        self.port = port
        self.moved = moved
        self.ip = None
        self.advertiser = None
        self.stopping = threading.Event()
        self.check()
        threading.Thread(target=self.watch, name="address", daemon=True).start()

    # Check the address every so often until stopped
    def watch(self):
        # Runs until Nestor stops
        while not self.stopping.wait(CHECK_SECONDS):
            self.check()

    # Announce Nestor again when its address is a new one, or its network was gone and came back
    def check(self):
        # An error means there's no network, the same as only having this computer's own address
        try:
            ip = self.find_ip()
        except OSError:
            ip = "127.0.0.1"

        # Still announced at this address: nothing to do
        if ip == self.ip and self.advertiser:
            return
        self.take_down()

        # No network the phone could reach Nestor on: wait for one
        if ip.startswith("127."):
            return

        # A failure is tried again at the next check, and doesn't stop Nestor
        try:
            self.advertiser = Advertiser(ip, self.port)
        except Exception as error:
            log.warning("Datebook won't be able to find Nestor on the network: %s", error)
            return
        before, self.ip = self.ip, ip

        # Everything else that uses the address hears about a change
        if before and before != ip:
            log.info("Nestor's address changed from %s to %s", before, ip)
            self.moved(ip)

    # Take the last announcement down, if there is one
    def take_down(self):
        advertiser, self.advertiser = self.advertiser, None

        # Its network may be gone already, so a failure doesn't matter
        try:
            if advertiser:
                advertiser.stop()
        except Exception as error:
            log.info("The old announcement couldn't be taken down: %s", error)

    # Stop watching and announcing
    def stop(self):
        self.stopping.set()
        self.take_down()

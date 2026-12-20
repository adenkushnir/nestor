# Wires the speaker, announcer, web server and watchers together into one running Nestor service
import logging
import os
import socket
import threading
from werkzeug.serving import make_server
from nestor import datebook
from nestor import govee
from nestor import repair
from nestor import tts
from nestor.announcer import Announcer
from nestor.config import load_secrets
from nestor.discovery import Advertiser
from nestor.event_alerts import EventAlerts
from nestor.github_watch import GitHubWatcher
from nestor.govee import GoveeLights
from nestor.heat_watch import HeatWatcher
from nestor.reminders import ReminderScheduler
from nestor.timers import TimerScheduler
from nestor.card_types import CardTypesScheduler
from nestor.wall_cards import CardScheduler
from nestor.trip_watch import TripWatcher
from nestor.server import create_app
from nestor.speaker import Speaker
from nestor.study import StudyScheduler
from nestor.spotify import Spotify
log = logging.getLogger(__name__)

# Find this computer's IP address on the network that leads to the speaker
def lan_ip_towards(host):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((host, 8009))  # UDP connect sends nothing; it just picks the right network
        return probe.getsockname()[0]

# This computer's IP address on its own network, for when there's no speaker to find it by (127.0.0.1 if offline)
def lan_ip():
    # Any outside address picks the network; with none, only this computer can reach Nestor
    try:
        return lan_ip_towards("8.8.8.8")
    except OSError:
        return "127.0.0.1"

# The Google speaker, or on a Windows PC away from it (standing in for the board), the PC's own speakers
def connect_speaker(settings):
    # Only a PC falls back; the board stops with the error and its service tries again
    try:
        return Speaker(settings.get("speaker_name"), settings.get("speaker_host"))
    except RuntimeError as error:
        # Anywhere but Windows (the board) the error stands
        if os.name != "nt":
            raise
        from nestor.demo.local_speaker import LocalSpeaker
        log.warning("%s Speaking through this PC's speakers instead", error)
        return LocalSpeaker()

# The running service: connected speaker, announcer, web server in a background thread, and optional watchers
class Service:
    # Connect to the speaker and start the web server; watchers only run in the full service, not for speak.py
    def __init__(self, settings, watchers=False):
        tts.clean_cache()
        demo = settings.get("demo", False)
        port = int(settings.get("port", 8765))

        # The laptop demo speaks through the laptop and keeps its web server to this laptop
        if demo:
            from nestor.demo.local_speaker import LocalSpeaker
            self.speaker = LocalSpeaker()
            base_url = f"http://127.0.0.1:{port}"
        else:
            self.speaker = connect_speaker(settings)
            base_url = f"http://{self.network_ip()}:{port}"
        self.announcer = Announcer(self.speaker, settings, base_url)

        # The demo's brain is ready before the web server takes typed questions
        if demo:
            from nestor.demo import talk
            from nestor.trains import RailData
            talk.start(self.announcer, settings, load_secrets().get("ANTHROPIC_API_KEY", ""), RailData())
        self.web_server = make_server("127.0.0.1" if demo else "0.0.0.0", port, create_app(self.announcer, settings),
                                      threaded=True)
        self.web_thread = threading.Thread(target=self.web_server.serve_forever, name="web", daemon=True)
        self.web_thread.start()
        log.info("Web server on %s", base_url)
        self.advertiser = None
        repair.parts["service"] = self
        trial = watchers and settings.get("trial", False)
        scheduled = watchers and not trial

        # Trial mode, for trying Nestor on a second machine (the Tinker Board) while the first keeps running
        if trial:
            log.info("Trial mode: no reminders, heads-ups, timers ringing, GitHub alerts, Spotify or Datebook here")

        # Only the full service tells Datebook where it is (not in trial mode or the demo); a failure there doesn't
        # stop Nestor
        if scheduled and not demo:
            # Announce on the same network as the speaker
            try:
                self.advertiser = Advertiser(self.network_ip(), port)
            except Exception as error:
                log.warning("Datebook won't be able to find Nestor on the network: %s", error)

        # Reminders, event heads-ups, timers, alarms, study sessions and the trip watch only run in the full service, so a quick speak.py never speaks
        # them twice (nor a trial copy)
        if scheduled:
            repair.parts.update(reminders=ReminderScheduler(self.announcer, settings),
                                events=EventAlerts(self.announcer, settings),
                                timers=TimerScheduler(self.announcer, settings),
                                cards=CardScheduler(self.announcer, settings), study=StudyScheduler(),
                                card_types=CardTypesScheduler(self.announcer, settings),
                                trips=TripWatcher(self.announcer))

        # The phone hears when the saved moods or the lights change, so Datebook's Moods list and widget keep up
        if datebook.ping not in govee.listeners:
            govee.listeners.append(datebook.ping)

        # Govee lights, if any answer on the Wi-Fi (their port can only be used by one program at a time)
        if watchers and settings.get("govee", True):
            # Nestor runs without lights if their port is taken
            try:
                GoveeLights(settings.get("light_groups"), settings.get("plain_lights") or "",
                            settings.get("signal_lights") or "", settings.get("strip_places"))
            except OSError as error:
                log.warning("Govee lights are off: %s", error)

        # Spotify, once its Client ID is in .env (the sign-in itself happens in the browser, see the README); not in
        # trial mode, where two copies would take turns renewing the same sign-in
        if scheduled and settings.get("spotify", True) and load_secrets().get("SPOTIFY_CLIENT_ID"):
            Spotify(load_secrets()["SPOTIFY_CLIENT_ID"], int(settings.get("music_duck_volume", 20)))

        # GitHub alerts can be turned off in config.yaml
        if scheduled and settings.get("github_watch", True):
            repair.parts["github"] = GitHubWatcher(self.announcer, settings)

        # The board's temperature is watched in the full service (on a PC there's none, and the watcher stops)
        if watchers:
            repair.parts["heat"] = HeatWatcher(self.announcer, settings)

        # A Nestor that follows a restart Claude asked for notes that it's back
        if watchers:
            repair.back_from_restart()

        # Hey John runs in the full service; he loads in the background, as his libraries take a while
        if watchers and settings.get("john", True):
            log.info("Hey John is starting in the background (this takes about a minute)")
            threading.Thread(target=self.start_john, args=(settings,), name="john-start", daemon=True).start()

    # Start Hey John, or log what's missing for it (the rest of Nestor runs either way)
    def start_john(self, settings):
        from nestor.john import John  # Imported here only: John's libraries load slowly, and speak.py doesn't need them
        from nestor.john import missing_setup
        secrets = load_secrets()
        problems = missing_setup(settings, secrets)

        # John needs his keys and wake word first
        if problems:
            log.info("Hey John is off until these are set up: %s", "; ".join(problems))
            return
        John(self.announcer, settings, secrets)

    # This computer's address on the speaker's network, or on its own network when the PC's speakers stand in
    def network_ip(self):
        # The PC's speakers say 127.0.0.1, which the phone can't reach
        if self.speaker.host == "127.0.0.1":
            return lan_ip()
        return lan_ip_towards(self.speaker.host)

    # Stop the web server and network announcement, and disconnect from the speaker
    def stop(self):
        # Only the full service announces itself
        if self.advertiser:
            self.advertiser.stop()
        self.web_server.shutdown()
        self.speaker.disconnect()

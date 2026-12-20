# The laptop's own speakers in place of the Google speaker: plays the speech, chimes and rings from the cache folder
# through Windows' built-in media player (MCI), with the same calls as nestor.speaker.Speaker
import ctypes
import logging
import os
import threading
import time
from nestor.config import CACHE_DIR
log = logging.getLogger(__name__)
mci = ctypes.windll.winmm.mciSendStringW

# Send one MCI command and return its answer text; raises if Windows refuses it
def mci_command(command):
    answer = ctypes.create_unicode_buffer(256)
    error = mci(command, answer, 255, 0)

    # A non-zero result is an MCI error code
    if error:
        message = ctypes.create_unicode_buffer(256)
        ctypes.windll.winmm.mciGetErrorStringW(error, message, 255)
        raise RuntimeError(f"Windows couldn't play it: {message.value}")
    return answer.value

# The laptop speakers, standing in for the Google speaker
class LocalSpeaker:
    # Nothing to connect to
    def __init__(self):
        self.name = "Laptop speakers"
        self.host = "127.0.0.1"
        self.level = 1.0
        self.play_counter = 0
        self.interrupted = threading.Event()  # Set to cut short what's playing now
        log.info("Speaking through the laptop speakers")

    # Set the volume Nestor plays at (0.0 to 1.0)
    def set_volume(self, volume):
        self.level = max(0.0, min(1.0, volume))

    # Nothing else plays here, so only the volume is remembered
    def snapshot(self):
        return {"volume": self.level, "resume": None}

    # The volume Nestor plays at (0.0 to 1.0)
    def volume(self):
        return self.level

    # Put the volume back if it was changed
    def restore(self, saved, restore_volume=False):
        # Only a changed volume is put back
        if restore_volume:
            self.level = saved["volume"]

    # Play one file from Nestor's /media/ address and wait until it ends; expected_seconds ends it early (John's clips
    # carry silence after their last word). on_start is called the moment it starts; length_seconds is only for the
    # Google speaker. Returns "done", or "interrupted" if interrupt() cut it short.
    def play_and_wait(self, url, content_type, expected_seconds=None, max_seconds=180, on_start=None,
                      length_seconds=None):
        file_path = os.path.join(CACHE_DIR, url.rsplit("/media/", 1)[-1])
        self.play_counter += 1
        alias = f"nestor{self.play_counter}"
        kind = "waveaudio" if file_path.lower().endswith(".wav") else "mpegvideo"
        mci_command(f'open "{file_path}" type {kind} alias {alias}')

        # The file is always closed, even if playing fails
        try:
            # The wave player has no volume setting; the mp3 player does (0 to 1000)
            if kind == "mpegvideo":
                mci_command(f"setaudio {alias} volume to {int(self.level * 1000)}")
            mci_command(f"play {alias}")
            started = time.monotonic()

            # Whoever asked hears that the sound has started (the wall's words follow it)
            if on_start:
                on_start()
            ends = started + (expected_seconds + 0.3 if expected_seconds else max_seconds)

            # Check a few times a second until it stops, runs its expected length, or is cut short
            while time.monotonic() < ends:
                # John cutting in stops it
                if self.interrupted.is_set():
                    return "interrupted"
                elif mci_command(f"status {alias} mode") != "playing" and time.monotonic() - started > 0.3:
                    return "done"
                time.sleep(0.05)
            return "done"
        finally:
            mci_command(f"close {alias}")

    # Nothing to disconnect
    def disconnect(self):
        pass

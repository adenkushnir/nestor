# The microphone mute: while it's on, John doesn't listen for "Hey John" at all (saying "stop" to a ringing alarm still
# works). Switched on and off from the wall's Mic button, Claude and the phone; it stays as set, through restarts too.
import logging
import os
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
MUTE_PATH = os.path.join(DATA_DIR, "mic_mute.json")  # {"muted": true or false}
listeners = []  # Functions called (with no arguments) when the mute changes: the wall's live feed, the phone
log = logging.getLogger(__name__)
is_muted = bool(read_json(MUTE_PATH, {}).get("muted"))  # Read once; John checks it with every microphone frame

# True while John can't be woken
def muted():
    return is_muted

# Mute or unmute the microphone (by says who did it, for the log); returns whether it's muted now
def set_muted(wanted, by="the wall"):
    global is_muted
    wanted = bool(wanted)

    # Only a real change is saved, logged and sent on
    if wanted != is_muted:
        is_muted = wanted
        write_json(MUTE_PATH, {"muted": wanted})
        log.info("Hey John %s from %s", "muted" if wanted else "unmuted", by)

        # A listener's problem never stops the mute
        for listener in listeners:
            try:
                listener()
            except Exception as error:
                log.info("A mic mute listener failed: %s", error)
    return wanted

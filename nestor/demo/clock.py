# The demo's own clock: all of Nestor believes it's the time set on the demo page, and the clock runs on from there
# (time-machine moves Python's clock for the whole program, so every datetime.now() follows with no other changes)
import datetime
import logging
import os
import threading
import time
import time_machine
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
SAVED_PATH = os.path.join(DATA_DIR, "demo_clock.json")
log = logging.getLogger(__name__)
traveller = None  # The running time-machine trip
lock = threading.Lock()

# The real time now, as seconds since 1970 (outside the demo's clock)
def real_seconds():
    return time_machine.escape_hatch.time.time() if traveller else time.time()

# How many seconds the demo's clock is ahead of the real one (negative when behind)
def offset_seconds():
    return datetime.datetime.now().timestamp() - real_seconds()

# Start the demo's clock where it was left (the same distance from the real time), or at the real time
def start():
    global traveller
    offset = float(read_json(SAVED_PATH, {}).get("offset", 0))
    moment = datetime.datetime.fromtimestamp(real_seconds() + offset).astimezone()
    traveller = time_machine.travel(moment, tick=True).start()
    patch_edge_voice()
    log.info("Demo clock starts at %s", moment.strftime("%A %I:%M %p"))

# Move the demo's clock to a time on the demo's current day ("HH:MM"), and keep it running from there
def set_time_of_day(clock_text):
    hour, minute = (int(part) for part in clock_text.split(":"))
    # One move at a time
    with lock:
        moment = datetime.datetime.now().replace(hour=hour % 24, minute=minute % 60, second=0, microsecond=0)
        traveller.move_to(moment.astimezone())
        write_json(SAVED_PATH, {"offset": offset_seconds()})
    log.info("Demo clock moved to %s", moment.strftime("%I:%M %p"))

# Edge's voice service signs each request with the time, so it must always see the real time
def patch_edge_voice():
    # Older edge-tts versions have no clock of their own to patch
    try:
        from edge_tts.drm import DRM
    except ImportError:
        return
    DRM.get_unix_timestamp = staticmethod(lambda: real_seconds() + DRM.clock_skew_seconds)

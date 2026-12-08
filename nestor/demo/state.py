# What the demo page sets and shows: the weather picked, whether "Hey John" listens, the hold-to-talk button, and the
# chat log of everything said to John and what he answered (typed, held or hands-free)
import datetime
import os
import threading
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
SAVED_PATH = os.path.join(DATA_DIR, "demo_state.json")
WEATHERS = ("clear", "partly", "overcast", "wet", "storm", "snow", "fog")
LOG_KEPT = 60
saved = read_json(SAVED_PATH, {})
weather = saved.get("weather") if saved.get("weather") in WEATHERS else "clear"
hands_free = False  # "Hey John" starts off; the switch on the page turns him on
holding = threading.Event()  # Set while the hold-to-talk button is held down
chat = []  # {"who": "me"|"john"|"note", "how": "Typed"|"Hold to talk"|"Hey John"|"", "text", "time"}
version = 0
changed = threading.Condition()

# Tell the demo page's live feed that something changed
def poke():
    global version
    # Wake everyone waiting
    with changed:
        version += 1
        changed.notify_all()

# Wait up to timeout seconds for a change after version; returns the latest version
def wait(seen, timeout):
    # Sleep until the version moves on or the time is up
    with changed:
        # Only wait if nothing newer is here already
        if version == seen:
            changed.wait(timeout)
        return version

# Pick the weather (one of WEATHERS) and keep it for the next start
def set_weather(name):
    global weather

    # Only known weathers
    if name not in WEATHERS:
        raise ValueError(f"weather must be one of {', '.join(WEATHERS)}")
    weather = name
    write_json(SAVED_PATH, {"weather": weather})
    poke()

# Turn hands-free "Hey John" on or off
def set_hands_free(on):
    global hands_free
    hands_free = bool(on)
    poke()

# Add a line to the chat log
def add(who, text, how=""):
    chat.append({"who": who, "how": how, "text": text, "time": datetime.datetime.now().strftime("%I:%M %p")})
    del chat[:-LOG_KEPT]
    poke()

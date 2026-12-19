# Watches Datebook's trips in the background: the evening before a trip its card pops up on the wall (with a soft
# chime, never in quiet hours), and when a flight in the next day is delayed, cancelled or moves gate, John says so once
# and the wall shows the change in orange.
import datetime
import logging
import os
import threading
import time
from nestor import datebook
from nestor import health
from nestor import wall_live
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
WATCH_PATH = os.path.join(DATA_DIR, "trip_watch.json")  # trips already popped up, and each flight's last gate and delay
LOOP_SECONDS = 60
EVENING_HOUR = 20  # The evening before a trip its card pops up from 8 PM (until 9 PM)
FLIGHT_HOURS = 30  # Flights departing within this many hours are watched
DELAY_STEP = 15  # A delay is said when it first reaches this many minutes, and again each time it grows this much
KEPT_DAYS = 14  # Flights and pop-ups older than this are forgotten
lock = threading.Lock()
log = logging.getLogger(__name__)

# Read a time Datebook sent ("2026-12-20T07:05"); None when it's missing or odd
def moment_of(text):
    # Missing or odd times are left out
    try:
        return datetime.datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None

# What's been watched so far: {"popped": ["<trip id>|<day>", ...], "flights": {"<number>|<day>": {"gate", "delay",
# "cancelled", "gate_was"}}}
def read_watch():
    watch = read_json(WATCH_PATH, {})
    return {"popped": list(watch.get("popped") or []), "flights": dict(watch.get("flights") or {})}

# Each flight's change the wall shows in orange, by its key ("UA1525|2026-12-20"): {"gate_was": "C71"}
def changes():
    with lock:
        return {key: {"gate_was": flight["gate_was"]} for key, flight in read_watch()["flights"].items()
                if flight.get("gate_was")}

# The trip whose card pops up now: one starting tomorrow, between 8 and 9 PM, not popped already (None otherwise)
def evening_trip(trips, popped, now):
    # Only in the evening hour
    if now.hour != EVENING_HOUR:
        return None
    tomorrow = (now + datetime.timedelta(days=1)).date().isoformat()
    return next((trip for trip in trips if str(trip.get("start") or "")[:10] == tomorrow and
                 f"{trip.get('id')}|{tomorrow}" not in popped), None)

# What John says about a flight that changed since it was last seen, and what to remember of it now: (words or None,
# the flight's new record)
def flight_news(event, before):
    flight = event.get("flight") or {}
    number = flight.get("number") or "Your flight"
    gate = str(flight.get("gate") or "")
    delay = int(flight.get("delay") or 0)
    cancelled = "cancel" in str(flight.get("text") or "").lower()
    record = {"gate": gate, "delay": delay, "cancelled": cancelled, "gate_was": before.get("gate_was", "")}
    departs = moment_of(flight.get("departs"))
    leaves = f"; it now leaves at {departs.hour % 12 or 12}:{departs.minute:02d}" if departs else ""

    # Cancelled, a new gate, or a delay that's new or grew; the first sight of a flight is only noted
    if not before:
        return None, record
    elif cancelled and not before.get("cancelled"):
        return f"Heads up: {number} is cancelled.", record
    elif gate and before.get("gate") and gate != before["gate"]:
        record["gate_was"] = before["gate"]
        return f"Heads up: {number} moved to gate {gate}.", record
    elif delay >= DELAY_STEP and delay - int(before.get("delay") or 0) >= DELAY_STEP:
        return f"Heads up: {number} is delayed {delay} minutes{leaves}.", record
    return None, record

# One watch round: pop up tomorrow's trip in the evening, and say each flight change once; returns what it did, for
# the log and tests
def watch_round(announcer, chime, now):
    snapshot = datebook.read_state(now)
    trips = [trip for trip in (snapshot.get("lists") or {}).get("trips") or [] if isinstance(trip, dict)]
    quiet = announcer.quiet_hours.is_quiet(now)
    did = []

    # One change to the watch file at a time
    with lock:
        watch = read_watch()
        trip = None if quiet else evening_trip(trips, watch["popped"], now)

        # The evening before a trip: its card goes up with a soft chime
        if trip:
            watch["popped"].append(f"{trip.get('id')}|{(now + datetime.timedelta(days=1)).date().isoformat()}")
            wall_live.show("tripcard", {"id": str(trip.get("id") or "")})
            chime()
            did.append(f"popped {trip.get('title')}")

        # Each flight departing in the next day: anything new is said once
        for event in snapshot.get("events") or []:
            flight = (event.get("flight") or {}) if isinstance(event, dict) else {}
            departs = moment_of(flight.get("departs")) or moment_of(event.get("start")) if flight else None

            # Only flights still to come within the window
            if not flight.get("number") or not departs or not now < departs <= now + datetime.timedelta(
                    hours=FLIGHT_HOURS):
                continue
            key = f"{flight['number']}|{departs.date().isoformat()}"
            words, watch["flights"][key] = flight_news(event, watch["flights"].get(key) or {})

            # Said once (held for the morning in quiet hours, like any alert)
            if words:
                announcer.alert(words, "datebook", key=f"trip-watch|{key}|{words}")
                did.append(words)
        old = (now - datetime.timedelta(days=KEPT_DAYS)).date().isoformat()
        watch["popped"] = [item for item in watch["popped"] if item.split("|")[-1] >= old]
        watch["flights"] = {key: value for key, value in watch["flights"].items() if key.split("|")[-1] >= old}
        write_json(WATCH_PATH, watch)
    return did

# Runs the watch every minute in the background
class TripWatcher:
    # Start the background loop
    def __init__(self, announcer):
        self.announcer = announcer
        self.stopped = False  # Set to end this loop, when a new one takes over (a restart)
        threading.Thread(target=self.run, name="trip-watch", daemon=True).start()

    # The soft chime on the speaker, like a card popping up
    def chime(self):
        from nestor.sounds import play_sound  # Imported here only: sounds load the chime maker

        # A chime that can't play is only logged
        try:
            play_sound(self.announcer, "card")
        except Exception as error:
            log.info("Trip chime didn't play: %s", error)

    # A round every minute, for as long as Nestor runs
    def run(self):
        # Runs as long as Nestor does
        while not self.stopped:
            # A failing round is logged and the loop goes on
            try:
                # Each thing it did goes in the log
                for line in watch_round(self.announcer, self.chime, datetime.datetime.now()):
                    log.info("Trip watch: %s", line)
                health.worked("trips")
            except Exception as error:
                log.warning("Trip watch round failed: %s", error)
                health.failed("trips", error)
            time.sleep(LOOP_SECONDS)

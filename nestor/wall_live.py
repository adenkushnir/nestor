# The wall display's live feed: what has to show at once rather than at the next 20-second update. John's state (idle,
# listening, thinking, talking, follow-up) for the edge glow and the hare's eyes, what's ringing (with its Stop and
# Snooze card), the sleeping period (the night clock) with the first alarm, the timers counting down, a bigger screen
# John was asked to open, his commands for the wall (anything a tap can do, and more), and what Claude Code is doing,
# for John's office, with whether words are playing on the speaker and when in the message they come (John's mouth
# moves there, and rests in the pauses). The wall reports back what it's showing, so John can see it; tweaks to the
# wall undo themselves, and his last action can be undone.
import datetime
import os
import threading
from nestor import health
from nestor import mic_mute
from nestor import office
from nestor import study
from nestor import timers
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
JOHN_STATES = ("idle", "listening", "thinking", "talking", "followup")
WALL_VIEWS = ("week", "weather", "fencing", "trip", "lists", "trains", "playing", "office", "gaming", "close")
# The screens that can be shown: the wall's, John's journey preview and one trip's card (both come with their data)
SHOWN_VIEWS = WALL_VIEWS + ("journey", "tripcard")
ALARM_AHEAD_HOURS = 24  # The night clock shows the first alarm within this many hours
changed = threading.Condition()
version = 0
john_state = "idle"
john_window = 0  # How long the follow-up John is in listens for (0 when he isn't)
big_request = None  # The last bigger screen asked for: {"view": "week", "id": 3} (the id tells a new ask from an old)
commands = []  # The last few commands for the wall, oldest first: {"action": "list", "args": {...}, "id": 7}
command_id = 0
KEPT_COMMANDS = 10
LITE_WORDS = {"hot": "the lite look is on because the board is hot (85 °C; off again at 74 °C)",
              "slow": "the lite look is on for 10 minutes because the frames couldn't keep up",
              "forced": "the lite look is forced on (?lite=1)"}
screen = {}  # What the wall last said it shows (see describe_screen), with "at", when it said so
TWEAKS_PATH = os.path.join(DATA_DIR, "wall_tweaks.json")
RAIL_CARDS = ("later", "trains", "foil", "music")  # The rail's cards that can be hidden for the day
COMMANDS = ("open", "close", "flip", "list", "stops", "scroll", "week", "off", "wake", "dim", "bright", "hide",
            "unhide", "keep_on", "press", "glow", "card", "card_close", "card_keep_up")
last_action = None  # John's last wall action and how to undo it: {"did": "...", "undo": [(action, args), ...]}

# Tell everyone watching the feed that something changed
def poke():
    global version

    # Wake every waiting feed
    with changed:
        version += 1
        changed.notify_all()

# Set John's state ("idle", "listening", "thinking", "talking" or "followup"); window is how many seconds a follow-up
# listens, so the wall's glow can dim over it
def set_john(state, window=0):
    global john_state, john_window

    # Only a real change is sent on
    if state in JOHN_STATES and (state, window) != (john_state, john_window):
        john_state = state
        john_window = window if state == "followup" else 0
        poke()

# Open a bigger screen on the wall (one of WALL_VIEWS, or "journey" with its data), or close it ("close"); returns
# what was asked
def show(view, data=None):
    global big_request

    # Only the wall's screens
    if view not in SHOWN_VIEWS:
        raise ValueError(f"the wall has no {view!r} screen; use one of {', '.join(WALL_VIEWS)}")
    big_request = {"view": view, "id": (big_request or {}).get("id", 0) + 1}

    # A journey brings what it shows, so the wall doesn't wait for its next update
    if data is not None:
        big_request["data"] = data
    poke()
    return big_request

# The wall's tweaks that undo themselves, and whether the trains screen is flipped (kept on disk): {"flipped": bool,
# "off_until", "dim_until", "awake_until" (ISO times or ""), "hidden": {card: ISO until}, "station": code,
# "station_until": ISO}
def tweaks(now=None):
    now = now or datetime.datetime.now()
    saved = read_json(TWEAKS_PATH, {})
    found = {"flipped": bool(saved.get("flipped")), "hidden": {}}

    # Each timed tweak counts only until its time
    for key in ("off_until", "dim_until", "awake_until", "station_until"):
        until = saved.get(key) or ""
        found[key] = until if until and datetime.datetime.fromisoformat(until) > now else ""
    found["station"] = saved.get("station", "") if found["station_until"] else ""

    # Hidden rail cards come back at their time
    for card, until in (saved.get("hidden") or {}).items():
        if datetime.datetime.fromisoformat(until) > now:
            found["hidden"][card] = until
    return found

# Change the wall's tweaks (only the keys given), save them and tell the wall
def set_tweaks(**changes):
    saved = read_json(TWEAKS_PATH, {})
    saved.update(changes)
    write_json(TWEAKS_PATH, saved)
    poke()

# Send the wall a command (one of COMMANDS, with its arguments); returns it (the wall acts on each new id, so quick
# commands in a row all arrive)
def send(action, **args):
    global commands, command_id

    # Only the wall's own commands
    if action not in COMMANDS:
        raise ValueError(f"the wall has no {action!r} command")
    command_id += 1
    sent = {"action": action, "args": args, "id": command_id}
    commands = (commands + [sent])[-KEPT_COMMANDS:]
    poke()
    return sent

# Remember what the wall says it shows
def report(shown):
    global screen
    screen = dict(shown or {}, at=datetime.datetime.now().isoformat(timespec="seconds"))

# What's on the wall in a line for John: the screen that's open (its tab, train, page), the cards stacked, and any
# tweak (off, dimmed, hidden cards, flipped trains); "" when the wall hasn't said
def describe_screen(now=None):
    now = now or datetime.datetime.now()
    parts = []

    # Nothing heard from the wall in the last 2 minutes
    if not screen.get("at") or now - datetime.datetime.fromisoformat(screen["at"]) > datetime.timedelta(minutes=2):
        return ""

    # What's covering the wall
    if screen.get("off"):
        parts.append("the screen is off")
    elif screen.get("night"):
        parts.append("the night clock is showing")
    elif screen.get("open"):
        detail = ", ".join(str(value) for value in (screen.get("detail"), screen.get("closes")) if value)
        parts.append(f"the {screen['open']} screen is open" + (f" ({detail})" if detail else ""))
    else:
        parts.append("the main wall is showing")

    # The study session's card covers the wall while it's up
    if study.card_showing(now):
        parts.append("the Study timer card is up (full screen)")

    # Cards up, top first
    if screen.get("cards"):
        parts.append("cards up (top first): " + ", ".join(screen["cards"]))
    state = tweaks(now)

    # Tweaks in force
    if state["dim_until"]:
        parts.append("dimmed")
    if state["hidden"]:
        parts.append("hidden today: " + ", ".join(state["hidden"]))
    if state["flipped"]:
        parts.append("the Trains screen is flipped to the way back")

    # The lite look holds the wall still: the chip is hot, the frames couldn't keep up, or it was asked for
    if screen.get("lite"):
        parts.append(LITE_WORDS.get(screen["lite"], "the lite look is on"))

    # How smoothly it draws
    if screen.get("fps"):
        parts.append(f"drawing {screen['fps']} frames a second")
    return "On the wall: " + "; ".join(parts) + "."

# Remember John's last wall action and the commands that undo it
def remember(did, undo):
    global last_action
    last_action = {"did": did, "undo": undo}

# Undo John's last wall action; returns what was undone ("" when there's nothing)
def undo_last():
    global last_action

    # Nothing to undo
    if not last_action:
        return ""
    done = last_action
    last_action = None

    # Each step that puts it back
    for action, args in done["undo"]:
        # Tweaks are put back directly, screens are opened or closed, the rest are commands
        if action == "tweaks":
            set_tweaks(**args)
        elif action == "show":
            show(args["view"])
        else:
            send(action, **args)
    return done["did"]

# Wait until something changes (up to timeout seconds); returns the version now
def wait(seen, timeout):
    # Sleep until poked, unless something already changed
    with changed:
        changed.wait_for(lambda: version != seen, timeout)
        return version

# A countdown's name on its chip: its label, "Snoozed alarm", or its length ("10 min")
def chip_label(item):
    # A label wins, then a snoozed alarm, then the timer's length
    if item.get("label"):
        return item["label"].capitalize()
    elif item["kind"] == "alarm":
        return "Snoozed alarm"
    minutes = round(item.get("seconds", 0) / 60)
    return f"{minutes} min" if minutes else f"{item.get('seconds', 0)} s"

# What the ringing card says: a title ("Pasta timer is done", "7:00 AM · Gym") and the small label above it
def ring_card(item, now):
    clock = f"{now.hour % 12 or 12}:{now.minute:02d} {'AM' if now.hour < 12 else 'PM'}"
    minutes = round(item.get("seconds", 0) / 60)

    # A study session's switch says it; timers name their label or length; alarms show the time and their label
    if item["kind"] == "study":
        line1, line2 = study.ring_lines(item["line"])
        return {"kind": "study", "title": item["line"].rstrip("."), "sub": "Study session", "line1": line1,
                "line2": line2}
    elif item["kind"] == "timer":
        name = item["label"].capitalize() if item.get("label") else f"{minutes} min" if minutes else "Your"
        sub = f"Timer · {minutes} min" if minutes else "Timer"
        return {"kind": "timer", "title": f"{name} timer is done", "sub": sub}
    name = item["label"].capitalize() if item.get("label") else "Alarm"
    return {"kind": "alarm", "title": f"{clock} · {name}", "sub": "Snoozed alarm" if item.get("snoozed") else "Alarm"}

# Everything the live feed carries right now
def live_state(announcer, now=None):
    from nestor import card_types  # Imported here only: the card types import this module
    now = now or datetime.datetime.now()
    data = timers.timers_data(now)
    chips = []
    first_alarm = None

    # Timers and snoozed alarms count down on chips; the first other alarm shows on the night clock
    for item in data["items"]:
        rings = datetime.datetime.fromisoformat(item["rings"])

        # Only what's still to come
        if rings <= now:
            continue
        elif item["kind"] == "timer" or item.get("snoozed"):
            chips.append({"label": chip_label(item), "ends": item["rings"], "total": item.get("seconds") or 0})
        elif not first_alarm and rings - now <= datetime.timedelta(hours=ALARM_AHEAD_HOURS):
            first_alarm = f"{rings.hour % 12 or 12}:{rings.minute:02d} {'AM' if rings.hour < 12 else 'PM'}"
    ringing = data["ringing"]
    return {"john": john_state, "john_window": john_window, "muted": mic_mute.muted(),
            "ringing": ring_card(ringing, now) if ringing else None,
            "sleeping": bool(announcer.quiet_hours.is_quiet()), "alarm": first_alarm, "timers": chips,
            "big": big_request, "commands": commands, "study": study.wall_state(now), "tweaks": tweaks(now),
            "office": office.office_state(now), "cards": card_types.wall_state(now),
            "speaking": announcer.words_playing, "speech": announcer.words,
            "started": health.started.isoformat(timespec="seconds")}
# The feed hears about every change to the timers and the ringing, the study session, and John's office (the card
# types add themselves, as they import this module)
timers.listeners.append(poke)
study.listeners.append(poke)
office.listeners.append(poke)
mic_mute.listeners.append(poke)

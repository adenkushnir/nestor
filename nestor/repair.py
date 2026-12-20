# Claude's repair tools, for the Claude app through the connector (never John's): a health report of every background
# job and data feed, the last lines of Nestor's log with secrets hidden, and a short list of fixes: run a feed now,
# restart a part or the whole service, check the config, clear a feed's cache. Only the parts and files named here can
# be touched: no shell commands, and no file outside data/ and cache/. Every fix is noted in data/logs/repairs.log and
# in the recent alerts.
import datetime
import json
import logging
import logging.handlers
import os
import re
import subprocess
import sys
import threading
import time
from nestor import campus_buses
from nestor import card_types
from nestor import datebook
from nestor import govee
from nestor import health
from nestor import mic_mute
from nestor import spotify
from nestor import study
from nestor import timers
from nestor import trains
from nestor import wall_cards
from nestor import wall_live
from nestor import weather
from nestor.announcer import add_to_history
from nestor.config import CACHE_DIR
from nestor.config import CONFIG_PATH
from nestor.config import DATA_DIR
from nestor.config import PROJECT_DIR
from nestor.config import SECRETS_PATH
from nestor.config import load_config
from nestor.config import load_secrets
from nestor.storage import read_json
from nestor.storage import write_json
LOG_DIR = os.path.join(DATA_DIR, "logs")
LOG_PATH = os.path.join(LOG_DIR, "nestor.log")  # Nestor's own log, also kept by the board's journal
REPAIRS_PATH = os.path.join(LOG_DIR, "repairs.log")  # Every fix Claude ran, one line each
RESTART_PATH = os.path.join(DATA_DIR, "restart.json")  # Left by a restart Claude asked for, for the Nestor that follows
LOG_BYTES = 1_000_000  # The log starts a new file at this size
LOG_FILES_KEPT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ (\w+) (\S+): ")  # A log line's start: time, level, name
LOG_TAIL_BYTES = 600_000  # The most of the log read back for one look
MAX_LOG_LINES = 200
USUAL_LOG_LINES = 50
LEVELS = ("debug", "info", "warning", "error")
STARTING_SECONDS = 180  # A job that hasn't reported yet this soon after the start is still starting
LEAVE_SECONDS = 2  # A restart waits this long, so its answer gets out first
STOP_SECONDS = 5  # The most the tidy stop before a restart may take
RESTART_EXIT_CODE = 1  # Leaving with this makes the board's service start Nestor again (Restart=on-failure)
RESTARTING_UNITS = ("on-failure", "always")  # The service's Restart= settings that bring Nestor back
REJECTED_WORDS = ("401", "403", "unauthorized", "forbidden", "invalid", "expired", "didn't accept", "not supported")
# What each job and feed is, and the parts of the log that are about it (the ends of its loggers' names)
FEEDS = {
    "weather": ("the forecast for home from Open-Meteo: briefing, wall and weather cards", ("weather", "briefing")),
    "datebook": ("Datebook's copy from the phone: plans, lists, reminders, to-dos", ("datebook", "crossoff")),
    "calendar": ("the calendar events in Datebook's copy", ("datebook", "event_alerts")),
    "trains": ("NJ Transit's live departure boards", ("trains",)),
    "buses": ("Rutgers campus buses: the timetable and live times", ("campus_buses",)),
    "music": ("what's playing on Spotify", ("spotify",)),
    "github": ("GitHub alerts: stars, CI results, issues and pull requests", ("github_watch",)),
    "reminders": ("the job that speaks Nestor's reminders", ("reminders",)),
    "events": ("the job that speaks heads-ups before calendar events", ("event_alerts",)),
    "timers": ("the job that rings timers and alarms", ("timers",)),
    "cards": ("the job that refreshes and pops up wall cards", ("wall_cards",)),
    "card_types": ("the job that keeps the card types' data fresh (buses, trains, weather...)", ("card_types",)),
    "study": ("the job that rings a study session's switches", ("study",)),
    "heat": ("the watch on the board's chip temperature", ("heat_watch",)),
    "lights": ("the Govee lights on the Wi-Fi", ("govee",)),
    "john": ("Hey John, the voice assistant", ("john", "brain", "speech_to_text", "microphone", "john_tools")),
    "speaker": ("the Google speaker and what Nestor says on it", ("speaker", "announcer", "tts")),
    "wall": ("the wall display's page on the 7-inch screen", ("wall", "wall_live")),
    "service": ("Nestor itself: starting up, the web server and these repair tools", ("service", "server", "repair",
                                                                                     "__main__", "health")),
}
LOOPS = ("github", "reminders", "events", "timers", "cards", "card_types", "heat")  # Jobs that are a loop a new one can replace
CAN_REFRESH = ("weather", "trains", "buses", "music", "github", "cards")
CAN_RESTART = ("service", "weather", "trains", "buses", "music") + LOOPS
CAN_CLEAR = ("weather", "buses", "trains", "cards", "speech")
SECRET_PATTERNS = (
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"), "[key hidden]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "[key hidden]"),
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), "[key hidden]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[token hidden]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[token hidden]"),
    (re.compile(r"(?i)(\b(?:access_|refresh_|id_|api_?|client_|user)?(?:token|key|password|passwd|secret|"
                r"authorization)\b[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,;]{6,}"), r"\1[hidden]"),
    (re.compile(r"\b[A-Za-z0-9_-]{40,}\b"), "[hidden]"),
)
log = logging.getLogger(__name__)
parts = {}  # The running Nestor's parts, put here as it starts: the service, the announcer, the wall, each job

# Write Nestor's log to data/logs/nestor.log as well (a few files of a megabyte each), so the logs tool can read it
def start_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=LOG_BYTES, backupCount=LOG_FILES_KEPT,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)

# Every secret Nestor holds, longest first: .env's values and the saved sign-in tokens
def known_secrets():
    found = {value: f"[{name} hidden]" for name, value in load_secrets().items() if len(value) >= 6}

    # The tokens saved in data/ (NJ Transit, Spotify, the connector's pairing)
    for file_name in ("njt_token.json", "spotify_token.json", "connector_token.json"):
        saved = read_json(os.path.join(DATA_DIR, file_name), {})

        # Each saved value that's a token's text
        for key, value in (saved.items() if isinstance(saved, dict) else []):
            # Only texts long enough to be a token (not dates or numbers)
            if isinstance(value, str) and "token" in key and len(value) >= 8:
                found[value] = "[token hidden]"
    return sorted(found.items(), key=lambda pair: -len(pair[0]))

# Text with every secret taken out: Nestor's own keys and tokens by their values, then anything shaped like one
def redact(text, secrets=None):
    text = str(text)

    # Nestor's own secrets, wherever they turn up
    for value, label in secrets if secrets is not None else known_secrets():
        text = text.replace(value, label)

    # Anything else that looks like a key, a token or a password
    for pattern, label in SECRET_PATTERNS:
        text = pattern.sub(label, text)
    return text

# A moment as the report writes it: "Dec 8 2:10 PM" ("never" for none)
def said(moment):
    # Nothing to say for a time that never was
    if not moment:
        return "never"
    moment = datetime.datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    return f"{moment.strftime('%b')} {moment.day} {weather.clock_text(moment)}"

# One job or feed's health: state ("ok", "stale", "broken" or "off"), when it last worked, its last error and when,
# its next run and a note
def status(state, last_success=None, last_error=None, last_error_at=None, next_run="", note=""):
    return {"state": state, "last_success": last_success, "last_error": last_error, "last_error_at": last_error_at,
            "next_run": next_run, "note": note}

# The health of a job or feed that reports to the health records: broken when its last try failed, stale when it
# hasn't worked for three of its rounds (every: seconds between them), ok otherwise
def from_record(name, now, every=None, next_run="", note=""):
    entry = health.read(name)
    ok_at, error_at = entry.get("ok_at"), entry.get("error_at")
    state = "ok"
    age = (now - datetime.datetime.fromisoformat(ok_at)).total_seconds() if ok_at else None
    starting = (now - health.started).total_seconds() < STARTING_SECONDS

    # Failing now, silent for too long, or never heard from (which is fine just after the start)
    if error_at and error_at > (ok_at or ""):
        state = "broken"
    elif every and age is not None and age > max(3 * every, 120) and not starting:
        state = "stale"
    elif every and age is None and not starting:
        state = "stale"
        note = note or "it hasn't run since Nestor started"

    # A loop's next round is one wait after its last
    if every and ok_at and not next_run:
        next_run = said(datetime.datetime.fromisoformat(ok_at) + datetime.timedelta(seconds=every)) if every >= 60 \
            else f"every {round(every)} seconds"
    return status(state, ok_at, entry.get("error") if error_at else None, error_at, next_run,
                  note or entry.get("note", ""))

# The settings the running Nestor uses (config.yaml as it was read at the start)
def settings():
    return parts.get("settings") or load_config()

# The weather for home: the last report kept, the last failed fetch, and when the next one is due
def weather_status(now):
    home = str(settings().get("home_location") or "").strip()

    # No home, no weather
    if not home:
        return status("off", note="home_location isn't set in config.yaml")
    key = weather.report_key(home, settings().get("temperature_unit", "fahrenheit"))
    found = weather.kept_report(key)
    failed = weather.failures.get(key)
    fetched = weather.fetched_at(found) if found else None
    usable = bool(fetched and abs(now - fetched) < datetime.timedelta(hours=weather.STALE_HOURS))

    # A failed fetch leaves an old forecast (stale) or none (broken); otherwise the next one comes when it's asked for
    if failed:
        retry = failed["at"] + datetime.timedelta(minutes=weather.RETRY_MINUTES)
        return status("stale" if usable else "broken", found and found["fetched"], failed["problem"],
                      failed["at"].isoformat(timespec="seconds"), f"{said(retry)}, when the wall next asks",
                      f"showing the forecast from {said(fetched)}, marked as old" if usable else "no forecast to show")
    elif not found:
        return status("ok", note="not asked for yet since Nestor started")
    due = fetched + datetime.timedelta(minutes=weather.FRESH_MINUTES)
    return status("ok", found["fetched"], next_run=f"{said(due)}, when the wall next asks",
                  note=f"{found['now']}°{found['unit']} in {found['place']}")

# Datebook's copy from the phone (the phone sends it; Nestor can't ask for it)
def datebook_status(now):
    state = datebook.read_state(now)
    pushes = "whenever the phone is on the home Wi-Fi (the phone sends it; Nestor can't ask)"

    # Never heard from, not heard from for a day, or fine
    if not state["connected"]:
        return status("off", next_run=pushes, note="no copy yet: is the phone paired? (python -m nestor --pair)")
    note = (f"phone {'home' if state['phone_home'] else 'not home'}; {len(state['waiting'])} plans waiting, "
            f"{len(state['reminders'])} reminders, {len(state['todos'])} to-dos")
    return status("stale" if state["stale"] else "ok", state["updated"], next_run=pushes,
                  note=("the phone hasn't checked in for over a day; " if state["stale"] else "") + note)

# The calendar inside Datebook's copy
def calendar_status(now):
    state = datebook.read_state(now)
    whole = datebook_status(now)

    # No copy at all, or one from a Datebook too old to send the calendar
    if not state["connected"]:
        return status("off", note="it comes with Datebook's copy, and there's none yet")
    elif not state["has_calendar"]:
        return status("off", state["updated"], note="this Datebook sends no calendar: update the app on the phone")
    return status(whole["state"], state["updated"], next_run=whole["next_run"],
                  note=f"{len(state['events'])} events from today to 14 days ahead")

# NJ Transit's boards (asked for while the wall or John needs them)
def trains_status(now):
    # Without the account there are no boards
    if not parts.get("rail"):
        return status("off", note="no NJ Transit account: NJT_USERNAME and NJT_PASSWORD in .env, then restart trains")
    token = read_json(trains.TOKEN_PATH, {}).get("saved")
    return from_record("trains", now, next_run="when the wall or John next asks (every 2 minutes with a trip set)",
                       note=f"sign-in token from {said(token)}" if token else "no sign-in token yet")

# The Rutgers buses: the timetable's age and the live times
def buses_status(now):
    stamp = os.path.join(campus_buses.FOLDER, "fetched")
    fetched = datetime.datetime.fromtimestamp(os.path.getmtime(stamp)) if os.path.exists(stamp) else None
    note = f"timetable from {said(fetched)}" if fetched else "no timetable yet (it's fetched when first asked for)"
    return from_record("buses", now, next_run="when a card, a journey or John next asks; the timetable weekly",
                       note=note)

# Spotify: set up, signed in, and its check of what's playing
def music_status(now):
    music = spotify.music

    # Not set up, not signed in, or checking every few seconds
    if not music:
        return status("off", note="Spotify isn't running: SPOTIFY_CLIENT_ID in .env and spotify: true, then restart "
                                  "music")
    elif not music.signed_in():
        return status("off", note="waiting for a sign-in: open /spotify/login in a browser on the machine Nestor "
                                  "runs on")
    playing = getattr(music, "now", None) or {}
    return from_record("music", now, spotify.IDLE_POLL_SECONDS, note="playing" if playing.get("playing") else
                       "nothing playing")

# A looping job (GitHub, reminders, heads-ups, timers, cards, heat): running, and when its last round was
def loop_status(name, now):
    job = parts.get(name)
    every = {"github": getattr(job, "poll_seconds", 300), "reminders": 15, "events": 15, "timers": timers.CHECK_SECONDS,
             "cards": wall_cards.LOOP_SECONDS, "heat": 60, "card_types": card_types.LOOP_SECONDS}[name]

    # Jobs this Nestor doesn't run (trial mode, a setting, no GitHub login, no chip to watch)
    if not job:
        return status("off", note="not running here (switched off in config.yaml, or trial mode)")
    elif name == "github" and not job.token:
        return status("off", note="the GitHub CLI isn't logged in on this machine: gh auth login, then restart github")
    elif name == "heat" and not health.read("heat"):
        return status("off", note="no chip temperature to watch on this machine")
    elif name == "timers" and timers.scheduler and timers.scheduler.ringing:
        return status("ok", health.read("timers").get("ok_at"), note="ringing now")
    found = from_record(name, now, every)
    failing = [f"{card['name']} ({card['error']})" for card in wall_cards.read_store()["cards"]
               if card.get("error") and not card.get("moved")] if name == "cards" else []

    # Cards that couldn't update are named
    if failing:
        found["note"] = "couldn't update: " + "; ".join(failing)
    return found

# The job that rings a study session's switches: running, and when its last round was
def study_status(now):
    # Off where this Nestor doesn't run it (trial mode)
    if not parts.get("study"):
        return status("off", note="not running here (trial mode)")
    return from_record("study", now, study.CHECK_SECONDS)

# The Govee lights found on the Wi-Fi
def lights_status(now):
    # Switched off, port taken, none answering, or found
    if not settings().get("govee", True):
        return status("off", note="govee: false in config.yaml")
    elif not govee.lights:
        return status("broken", note="the lights' port couldn't be opened (another program has it?); see logs lights")
    elif not govee.lights.devices:
        return status("stale", next_run="it looks again every 10 minutes",
                      note="no light answers on the Wi-Fi (is LAN Control on in the Govee app?)")
    return status("ok", next_run="it looks again every 10 minutes", note=f"{len(govee.lights.devices)} lights found")

# Hey John: listening, still loading, or not started
def john_status(now):
    module = sys.modules.get("nestor.john")
    starting = (now - health.started).total_seconds() < STARTING_SECONDS

    # Switched off, listening, loading, or missing something
    if not settings().get("john", True):
        return status("off", note="john: false in config.yaml")
    elif module and module.current:
        listening = "muted: not listening for Hey John" if mic_mute.muted() else "listening for Hey John"
        return status("ok", note=listening)
    elif starting:
        return status("ok", note="still loading (it takes a minute or two after a start)")
    missing = module.missing_setup(settings(), load_secrets()) if module else []
    return status("broken", note="Hey John isn't running: " + ("; ".join(missing) + " is missing" if missing else
                                                              "see logs john for why") + "; then restart service")

# The Google speaker Nestor talks through
def speaker_status(now):
    announcer = parts.get("announcer")
    speaker = getattr(announcer, "speaker", None)
    connected = getattr(getattr(getattr(speaker, "cast", None), "socket_client", None), "is_connected", True)

    # No speaker here, one that dropped off, or one that's there
    if not speaker:
        return status("off", note="no speaker in this mode")
    elif not connected:
        return status("broken", note=f"{speaker.name} isn't connected right now (it reconnects by itself; else "
                                     "restart service)")
    return status("ok", note=f"{speaker.name}{', speaking now' if announcer.busy() else ''}")

# The wall display's page, which tells Nestor what it shows whenever that changes
def wall_status(now):
    heard = wall_live.screen.get("at")
    line = wall_live.describe_screen(now)

    # Never heard from, quiet for a while (the night clock and a still screen are quiet too), or showing something
    if not heard:
        return status("off", note="no wall page has reported since Nestor started")
    return status("ok", heard, note=line or f"last heard from {said(heard)} (it only reports when its screen "
                                             "changes)")

# Nestor itself: when it started, how it runs, and the last restart Claude asked for
def service_status(now):
    back = health.read("restart")
    mode = "the laptop demo" if settings().get("demo") else "trial mode" if settings().get("trial") else \
        "the full service"
    note = f"running since {said(health.started)} as {mode}" + (
        ", started by systemd" if os.environ.get("INVOCATION_ID") else ", started by hand")

    # The last restart Claude asked for
    if back.get("asked"):
        note += f"; Claude's last restart was asked for {said(back['asked'])} and Nestor was back {said(back['ok_at'])}"
    return status("ok", note=note)

# Each job and feed's health, by name
STATUS = {"weather": weather_status, "datebook": datebook_status, "calendar": calendar_status,
          "trains": trains_status, "buses": buses_status, "music": music_status, "lights": lights_status,
          "john": john_status, "speaker": speaker_status, "wall": wall_status, "service": service_status,
          "study": study_status}

# One job or feed's health with its line for reading: "weather: BROKEN. Last success Dec 7 6:00 AM. Last error Dec 8
# 6:00 AM: 401 Unauthorized from Open-Meteo. Next run: ..."
def feed_health(name, now, secrets=None):
    # A check that fails itself is a finding, not a crash
    try:
        found = loop_status(name, now) if name in LOOPS else STATUS[name](now)
    except Exception as error:
        log.warning("Couldn't check %s: %s", name, error)
        found = status("broken", note=f"its health check failed: {error}")
    line = f"{name}: {found['state'].upper()}."

    # When it last worked, or that it never did when something is wrong
    if found["last_success"] or found["state"] in ("broken", "stale"):
        line += f" Last success {said(found['last_success'])}."

    # Its last error, with the message
    if found["last_error"]:
        found["last_error"] = redact(found["last_error"], secrets)
        line += f" Last error {said(found['last_error_at'])}: {found['last_error']}."
    note = found["note"][:1].upper() + found["note"][1:]
    line += (f" Next run: {found['next_run']}." if found["next_run"] else "") + (f" {note}." if note else "")
    return dict(found, name=name, what=FEEDS[name][0], line=redact(line, secrets))

# The health report: every job and feed (or the one asked for), what needs attention first, and what to try next
def health_report(component=""):
    now = datetime.datetime.now()
    everything = str(component or "").strip().lower() in ("", "all", "everything")
    names = list(FEEDS) if everything else [check_name(component, FEEDS, "look at")]
    secrets = known_secrets()
    feeds = [feed_health(name, now, secrets) for name in names]
    wrong = [feed for feed in feeds if feed["state"] in ("broken", "stale")]
    order = {"broken": 0, "stale": 1, "ok": 2, "off": 3}
    feeds.sort(key=lambda feed: order[feed["state"]])
    summary = (f"{len(wrong)} of {len(feeds)} need attention: " + ", ".join(feed["name"] for feed in wrong)) if wrong \
        else "Nothing is broken or stale." if len(feeds) > 1 else f"{feeds[0]['name']} is {feeds[0]['state']}."
    return {"now": said(now), "summary": summary, "feeds": feeds,
            "next": "For anything broken or stale: logs (component: its name) for the reason, then refresh or "
                    "restart it, then health again. config_check finds missing keys." if wrong else ""}

# The name of a job or feed as asked for, checked against the ones a tool may touch; raises ValueError naming them
def check_name(component, allowed, doing):
    name = str(component or "").strip().lower().replace(" ", "_")
    name = {"spotify": "music", "bus": "buses", "rutgers": "buses", "njt": "trains", "nestor": "service",
            "alerts": "github", "heads-ups": "events", "alarms": "timers", "tts": "speech", "display": "wall",
            "screen": "wall"}.get(name, name)

    # Only the names on the list
    if name not in allowed:
        raise ValueError(f"can't {doing} {component!r}: pick one of {', '.join(allowed)}")
    return name

# The last lines of Nestor's log, oldest first: only one job's (component) or from a level up when asked, with every
# secret hidden
def read_logs(lines, component, level):
    count = max(1, min(MAX_LOG_LINES, int(lines or USUAL_LOG_LINES)))
    level = str(level or "").strip().lower()
    wanted = str(component or "").strip().lower()
    names = FEEDS[check_name(wanted, FEEDS, "read the log of")][1] if wanted else ()

    # Only levels there are
    if level and level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}, or empty for all")
    elif not os.path.exists(LOG_PATH):
        raise ValueError("there's no log file yet: it starts with the first start of this version of Nestor (python "
                         "-m nestor); before that, only the board's journal has it")
    records = []

    # The older file first, so a log that just started a new file still has enough to show
    for path in (LOG_PATH + ".1", LOG_PATH):
        # Only files that are there
        if not os.path.exists(path):
            continue
        with open(path, "rb") as log_file:
            log_file.seek(max(0, os.path.getsize(path) - LOG_TAIL_BYTES))
            text = log_file.read().decode("utf-8", "replace")

        # Each line starts a new entry, or carries on the one before (an error's traceback)
        for line in text.splitlines():
            match = LOG_LINE.match(line)

            # A new entry, or more of the last one
            if match:
                records.append({"level": match.group(1).lower(), "name": match.group(2), "lines": [line]})
            elif records:
                records[-1]["lines"].append(line)
    floor = LEVELS.index(level) if level else 0
    kept = [record for record in records
            if (LEVELS.index(record["level"]) if record["level"] in LEVELS else len(LEVELS)) >= floor and
            (not names or record["name"].split(".")[-1] in names)]
    secrets = known_secrets()
    shown = [redact(line, secrets) for record in kept for line in record["lines"]][-count:]
    return {"lines": shown, "showing": f"the last {len(shown)} line{'' if len(shown) == 1 else 's'}" +
            (f" about {wanted}" if wanted else "") + (f" at {level} or worse" if level else ""),
            "note": "" if shown else "nothing in the log matches"}

# Note a fix Claude ran: in data/logs/repairs.log, in Nestor's log, and in the recent alerts (never spoken)
def note_repair(action, component, outcome, failed=False):
    now = datetime.datetime.now()
    outcome = redact(outcome)
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(REPAIRS_PATH, "a", encoding="utf-8") as repairs:
        repairs.write(f"{now.isoformat(timespec='seconds')} {action} {component}: "
                      f"{'FAILED: ' if failed else ''}{outcome}\n")
    log.info("Claude ran %s on %s: %s%s", action, component, "FAILED: " if failed else "", outcome)
    text = f"Claude ran {action} on {component}" + (f": it failed, {outcome}" if failed else "")
    announcer = parts.get("announcer")

    # One change to the alert history at a time, when there's an announcer to share it with
    if announcer:
        with announcer.held_lock:
            add_to_history(text, "claude", "logged")
    else:
        add_to_history(text, "claude", "logged")

# Run the weather for home now, whatever is kept
def refresh_weather():
    home = str(settings().get("home_location") or "").strip()

    # Nothing to fetch without a home
    if not home:
        raise ValueError("home_location isn't set in config.yaml")
    found = weather.report(home, settings().get("temperature_unit", "fahrenheit"), force=True)

    # An old report means the fetch failed
    if found["stale"]:
        raise RuntimeError(found["problem"])
    today = found["days"][0]
    return (f"{found['now']}°{found['unit']} and {weather.WEATHER_WORDS.get(found['code'], 'mixed')} in "
            f"{found['place']}, high {today['high']}, low {today['low']}")

# Ask NJ Transit for the saved trip's board now, and have the wall take a new one at its next look
def refresh_trains():
    rail = parts.get("rail")
    wall = parts.get("wall")

    # Boards need the account
    if not rail:
        raise ValueError("no NJ Transit account: NJT_USERNAME and NJT_PASSWORD in .env, then restart trains")
    trip = datebook.read_state().get("trip") or {}
    station = trip.get("from") or settings().get("train_from", "")

    # And a station to ask about
    if not station:
        raise ValueError("no trip is saved: set train_from and train_to in config.yaml, or a trip in Datebook")
    board = rail.departures(station)

    # The wall's kept boards are dropped
    if wall:
        wall.board_at = None
        wall.other = {}
    return f"{len(board)} departures on {rail.stations().get(station, station)}'s board"

# Fetch the Rutgers timetable and the live times now
def refresh_buses():
    before = health.read("buses").get("error_at", "")
    campus_buses.fetch_timetable()
    campus_buses.live = (0, {})
    running = len(campus_buses.predictions())
    after = health.read("buses")

    # A download that failed left its reason in the records
    if after.get("error_at", "") > before:
        raise RuntimeError(after.get("error") or "the download failed")
    buses = campus_buses.read_timetable() or {"trips": [], "stops": {}}
    return f"timetable with {len(buses['trips'])} runs and {len(buses['stops'])} stops; live times for {running} runs"

# Ask Spotify what's playing now
def refresh_music():
    music = spotify.music

    # Only once Spotify is set up and signed in
    if not music or not music.signed_in():
        raise ValueError("Spotify isn't signed in: open /spotify/login in a browser on the machine Nestor runs on")
    now = music.refresh_now()
    return f"playing {now.get('track')} by {now.get('artists')}" if now.get("playing") else "nothing is playing"

# Check GitHub now (anything new is announced as usual)
def refresh_github():
    watcher = parts.get("github")

    # Only with the watcher running and logged in
    if not watcher or not watcher.token:
        raise ValueError("GitHub alerts aren't running: log in with gh auth login on this machine, then restart github")
    watcher.check_all()
    health.worked("github")
    return "checked every repo; anything new was announced"

# Refresh every card that has a free source now (web look-ups are left to their own cap)
def refresh_cards():
    unit = settings().get("temperature_unit", "fahrenheit")
    cards = [card for card in wall_cards.read_store()["cards"]
             if card["source"].get("type", "none") not in ("none", "web")]

    # Each card with a free source
    for card in cards:
        wall_cards.refresh_card(card["id"], unit)
    failing = [f"{card['name']} ({card['error']})" for card in wall_cards.read_store()["cards"] if card.get("error")]
    return f"refreshed {len(cards)} cards" + (f"; couldn't update: {'; '.join(failing)}" if failing else "")

# How each feed is run now, by name
REFRESH = {"weather": refresh_weather, "trains": refresh_trains, "buses": refresh_buses, "music": refresh_music,
           "github": refresh_github, "cards": refresh_cards}

# Which service on this machine Nestor runs as ("nestor.service"), or "" when it wasn't started by systemd
def service_unit():
    # Only a Nestor that systemd started has one
    if not os.environ.get("INVOCATION_ID"):
        return ""

    # Linux says which service a program belongs to here
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as groups:
            names = re.findall(r"([\w@.-]+\.service)", groups.read())
    except OSError:
        return ""
    return names[-1] if names else ""

# Restart the whole service: Nestor leaves, and the board's service starts it again. Refused unless that service is
# sure to bring it back.
def restart_service():
    unit = service_unit()

    # Started by hand: nothing would start it again
    if not unit:
        raise ValueError("Nestor was started by hand here, not by the board's service, so nothing would start it "
                         "again: stop it with Ctrl+C in its window and start it again there")

    # The service must be one that starts Nestor again after it leaves
    try:
        answer = subprocess.run(["systemctl", "show", unit, "--property=Restart", "--value"], capture_output=True,
                                text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"couldn't check that {unit} starts Nestor again ({error}), so it stays up")

    # Anything else would leave Nestor off
    if answer not in RESTARTING_UNITS:
        raise ValueError(f"{unit} has Restart={answer or 'no'}, which wouldn't start Nestor again, so it stays up "
                         f"(the unit in board/nestor.service has Restart=on-failure)")
    write_json(RESTART_PATH, {"asked": datetime.datetime.now().isoformat(timespec="seconds")})
    threading.Thread(target=leave, name="restart", daemon=True).start()
    return ("Nestor is restarting now. It's back in about half a minute (Hey John a minute or two later). Call "
            "health then to see that it came back healthy.")

# Leave so the board's service starts Nestor again: a short wait for the answer to get out, a tidy stop, then out
def leave():
    time.sleep(LEAVE_SECONDS)
    service = parts.get("service")

    # Stop the web server and let go of the speaker, without waiting long for either
    if service:
        stopper = threading.Thread(target=service.stop, name="restart-stop", daemon=True)
        stopper.start()
        stopper.join(STOP_SECONDS)
    logging.shutdown()
    os._exit(RESTART_EXIT_CODE)

# At the start: when the last Nestor left for a restart Claude asked for, note that this one is back
def back_from_restart():
    asked = read_json(RESTART_PATH, {}).get("asked")

    # Only after such a restart
    if not asked:
        return
    os.remove(RESTART_PATH)
    seconds = round((datetime.datetime.now() - datetime.datetime.fromisoformat(asked)).total_seconds())
    health.worked("restart", f"back {seconds} seconds after Claude asked")
    with health.lock:
        health.record("restart")["asked"] = asked
    log.info("Back %d seconds after the restart Claude asked for", seconds)
    add_to_history(f"Nestor is back after the restart Claude asked for ({seconds} seconds)", "claude", "logged")

# Replace a looping job with a new one that reads config.yaml again; the old one ends at its next round
def restart_loop(name):
    from nestor.event_alerts import EventAlerts  # Imported here only: these start jobs, which only a restart needs
    from nestor.github_watch import GitHubWatcher
    from nestor.heat_watch import HeatWatcher
    from nestor.reminders import ReminderScheduler
    old = parts.get(name)
    announcer = parts.get("announcer")
    makers = {"github": GitHubWatcher, "reminders": ReminderScheduler, "events": EventAlerts,
              "timers": timers.TimerScheduler, "cards": wall_cards.CardScheduler, "heat": HeatWatcher,
              "card_types": card_types.CardTypesScheduler}

    # Only jobs this Nestor runs, and never a timer mid-ring
    if not old or not announcer:
        raise ValueError(f"{name} isn't running here (switched off in config.yaml, or trial mode), so there's nothing "
                         "to restart")
    elif name == "timers" and old.ringing:
        raise ValueError("a timer or alarm is ringing: stop it first, then restart timers")
    old.stopped = True
    parts[name] = makers[name](announcer, load_config())
    return f"a new {name} job is running; the old one ends at its next round"

# Sign Spotify's checker in again from .env and the saved sign-in
def restart_music():
    client_id = load_secrets().get("SPOTIFY_CLIENT_ID")
    old = spotify.music

    # Nothing to start without the Client ID
    if not client_id:
        raise ValueError("SPOTIFY_CLIENT_ID isn't in .env")
    elif old and not hasattr(old, "client_id"):
        raise ValueError("this Nestor plays made-up music (the demo), which has nothing to restart")

    # The old checker ends at its next look
    if old:
        old.stopped = True
        old.wake.set()
    spotify.Spotify(client_id, int(load_config().get("music_duck_volume", 20)))
    return "a new Spotify checker is running" + ("" if spotify.music.signed_in() else ", waiting for a sign-in")

# Read the NJ Transit account from .env again, for the wall and Claude's tools, and drop the kept boards
def restart_trains():
    secrets = load_secrets()
    wall = parts.get("wall")

    # Nothing to start without the account
    if not secrets.get("NJT_USERNAME") or not secrets.get("NJT_PASSWORD"):
        raise ValueError("NJT_USERNAME and NJT_PASSWORD aren't both in .env")
    rail = parts["rail"] = trains.RailData(secrets["NJT_USERNAME"], secrets["NJT_PASSWORD"])

    # The wall and Claude's tools use the new one from now on (John's own waits for a restart of the service)
    if wall:
        wall.rail = rail
        wall.board_at = None
        wall.other = {}
    del parts.get("connector_tools", [])[:]
    return "the NJ Transit account was read again from .env. " + refresh_trains()

# Forget the weather kept in memory and fetch it again
def restart_weather():
    weather.reports.clear()
    weather.failures.clear()
    return "the weather kept in memory was dropped. " + refresh_weather()

# Forget the bus timetable and live times kept in memory and fetch them again
def restart_buses():
    campus_buses.table = None
    campus_buses.live = (0, {})
    return "the timetable kept in memory was dropped. " + refresh_buses()

# How each part is restarted, by name (the looping jobs all the same way)
RESTART = {"service": restart_service, "weather": restart_weather, "trains": restart_trains,
           "buses": restart_buses, "music": restart_music}

# Delete a file, only inside data/ or cache/; returns 1 if it was there
def remove_file(path):
    real = os.path.realpath(path)

    # Nothing outside Nestor's own two folders
    if not any(real.startswith(os.path.realpath(folder) + os.sep) for folder in (DATA_DIR, CACHE_DIR)):
        raise ValueError(f"{os.path.basename(path)} isn't in Nestor's data or cache folder")
    elif not os.path.isfile(real):
        return 0
    os.remove(real)
    return 1

# Delete the files in a folder that pass a test (never folders, never anything outside data/ and cache/)
def remove_files(folder, wanted=lambda name: True):
    # A folder that isn't there has nothing to clear
    if not os.path.isdir(folder):
        return 0
    return sum(remove_file(os.path.join(folder, name)) for name in os.listdir(folder) if wanted(name))

# Clear one feed's kept data, so it's fetched fresh the next time it's needed; returns what went
def clear_cache(name):
    # Each feed's own files and memory
    if name == "weather":
        gone = remove_file(weather.REPORTS_PATH) + remove_file(weather.LOCATION_PATH)
        weather.reports.clear()
        weather.failures.clear()
        return f"the kept forecasts and looked-up places ({gone} files); the next look fetches them again"
    elif name == "buses":
        gone = remove_files(campus_buses.FOLDER, lambda file_name: file_name in campus_buses.KEPT_FILES + ("fetched",))
        campus_buses.table = None
        campus_buses.live = (0, {})
        return f"the Rutgers timetable ({gone} files); it's downloaded again when buses are next asked for"
    elif name == "trains":
        gone = remove_file(trains.STATIONS_PATH)
        wall = parts.get("wall")

        # The wall's kept boards go too
        if wall:
            wall.board_at = None
            wall.other = {}
        return (f"the station list ({gone} file) and the wall's kept boards; the sign-in token stays, as NJ Transit "
                "gives out only 5 a day")
    elif name == "cards":
        gone = remove_files(wall_cards.IMAGES_DIR)

        # One change to the cards at a time: each is due a refresh at the next round, keeping its last values
        with wall_cards.lock:
            store = wall_cards.read_store()

            # Every card with a source
            for card in store["cards"]:
                # Cards without a source have nothing to fetch
                if card["source"].get("type", "none") != "none":
                    card["refreshed"] = ""
            wall_cards.write_store(store)
        return f"the cards' downloaded pictures ({gone} files); every card with a source refreshes at its next turn"
    gone = remove_files(CACHE_DIR, lambda file_name: file_name.startswith("speech-"))
    return f"the generated speech ({gone} files); the chime stays"

# Whether a secret's last use was refused, from the records of the feeds that use it: the refusal, or ""
def refusal(feeds):
    # Each feed that uses the secret
    for name in feeds:
        entry = health.read(name)
        error = entry.get("error", "")

        # Only a failure that hasn't been followed by a success, and reads like a refusal
        if entry.get("error_at", "") > entry.get("ok_at", "") and any(word in error.lower()
                                                                     for word in REJECTED_WORDS):
            return redact(error)
    return ""

# Which settings, keys and sign-ins Nestor has, which are missing and which were refused; never their values
def config_check():
    secrets = load_secrets()
    config = load_config()
    openai = config.get("speech_to_text") == "openai"
    keys = []
    # Each key: its name, what it's for, whether Nestor needs it as set up, the feeds that use it, and a check of its
    # shape that gives away nothing ("" when it looks right)
    wanted = (
        ("ANTHROPIC_API_KEY", "Hey John, web cards and rule checks", config.get("john", True), ("john",),
         lambda key: "" if key.startswith("sk-ant-") else "doesn't look like an Anthropic key (those start sk-ant-)"),
        ("OPENAI_API_KEY", "John's hearing, with speech_to_text: openai", openai, ("john",), lambda key: ""),
        ("NJT_USERNAME", "NJ Transit trains", False, ("trains",), lambda key: ""),
        ("NJT_PASSWORD", "NJ Transit trains", False, ("trains",), lambda key: ""),
        ("SPOTIFY_CLIENT_ID", "Spotify", False, ("music",), lambda key: ""),
        ("GOOGLE_MAPS_KEY", "John's journeys (Routes and Places)", False, (),
         lambda key: "" if key.startswith("AIza") and len(key) == 39 else
         "isn't a plain Maps key (those start AIza and have 39 characters); a key bound to a service account is "
         "refused"),
    )

    # Each key: present, missing, the wrong shape, or refused the last time it was used
    for name, used_for, needed, feeds, shape in wanted:
        value = secrets.get(name, "")
        refused = refusal(feeds) if value else ""
        state = "missing" if not value else "refused" if refused else "wrong shape" if shape(value) else "present"
        keys.append({"name": name, "for": used_for, "state": state, "needed": bool(needed),
                     "note": refused or (shape(value) if value else "")})
    home = str(config.get("home_location") or "")
    watcher = parts.get("github")
    paired = read_json(datebook.PAIRED_PATH, [])
    njt_token = read_json(trains.TOKEN_PATH, {}).get("saved")
    values = [{"name": name, "state": "set" if str(config.get(name) or "").strip() else "empty", "note": note}
              for name, note in (
                  ("speaker_name", "empty means the only speaker found"), ("home_location", "weather and sun times"),
                  ("home_address", "where journeys start; empty uses home_location"),
                  ("train_from", "the usual trip; Datebook's saved trip wins"), ("train_to", ""),
                  ("quiet_hours", "empty means alerts are never held"), ("john_owner_name", ""),
                  ("nestor_url", "only needed on the PC, to find a Nestor on the board"))]
    home_value = next(value for value in values if value["name"] == "home_location")
    home_problem = ""

    # A street address as the home is worth a word (its town is what's looked up)
    if weather.STREET.match(home):
        home_value["note"] = ("holds a street address: the weather uses its town, and the address belongs in "
                              "home_address")

    # A home the weather service can't find means no weather, so it's a problem; one that can't be checked now isn't
    if home.strip():
        # Look it up the way the weather does (a place found before needs no request)
        try:
            found_as = weather.find_location(home)["name"]
            home_value["note"] += f"; the weather service finds it as {found_as}"
        except ValueError as error:
            # A street address is never repeated back, only what's wrong with it
            reason = ("it holds a street address whose town the weather service doesn't know; use 'Town, ST', a ZIP "
                      "code, or 'lat,lon'") if weather.STREET.match(home) else str(error)
            home_value["state"] = "not found"
            home_value["note"] = reason
            home_problem = f"home_location is not found ({reason}): needed for the weather and sun times"
        except Exception as error:
            home_value["note"] += f"; couldn't be checked just now: {weather.problem_text(error)}"
    sign_ins = [
        {"name": "Spotify", "state": "signed in" if spotify.music and spotify.music.signed_in() else "not signed in"},
        {"name": "GitHub CLI", "state": "logged in" if watcher and watcher.token else "not logged in, or GitHub "
         "alerts aren't running here"},
        {"name": "NJ Transit token", "state": f"saved {said(njt_token)}" if njt_token else "none yet"},
        {"name": "Datebook pairing", "state": f"{len(paired)} paired: " + ", ".join(
            sorted({str(device.get('kind', 'phone')) for device in paired})) if paired else "nothing paired"}]
    files = [{"name": name, "state": "there" if os.path.exists(path) else "missing"} for name, path in (
        ("config.yaml", CONFIG_PATH), (".env", SECRETS_PATH),
        ("the log (data/logs/nestor.log)", LOG_PATH))]

    # The speech model the board listens with, when that's how it's set up
    if config.get("speech_to_text") == "vosk":
        files.append({"name": "the Vosk model folder", "state": "there" if os.path.isdir(os.path.join(
            PROJECT_DIR, str(config.get("vosk_model")))) else "missing"})
    problems = [f"{key['name']} is {key['state']}" + (f" ({key['note']})" if key["note"] else "") +
                f": needed for {key['for']}" for key in keys
                if key["state"] in ("refused", "wrong shape") or (key["state"] == "missing" and key["needed"])]
    problems += [home_problem] if home_problem else []
    return {"keys": keys, "settings": values, "sign_ins": sign_ins, "files": files, "problems": problems,
            "note": "Values are never shown. A key Nestor has no use for as it's set up isn't a problem when missing."}

# Run a fix (refresh, restart or clear_cache) on one part, note it, and answer with what happened and that part's
# health after it
def run_fix(action, component, allowed, fix):
    name = check_name(component, allowed, action.replace("_", " "))

    # A fix that fails says why, and is noted as failed
    try:
        outcome = fix(name)
    except Exception as error:
        reason = redact(weather.problem_text(error) if name == "weather" else str(error) or type(error).__name__)
        note_repair(action, name, reason, failed=True)
        return {"ok": False, "ran": f"{action} on {name}", "error": f"{name}: {reason}",
                "next": f"logs (component: {name if name in FEEDS else 'service'}) shows more; config_check finds a "
                        "missing or refused key"}
    note_repair(action, name, outcome)
    answer = {"ok": True, "ran": f"{action} on {name}", "result": redact(outcome)}

    # A restart of the whole service has no health to show yet; anything else shows how the part is now
    if name == "service":
        answer["restarting"] = True
    elif name in FEEDS:
        answer["health"] = feed_health(name, datetime.datetime.now())["line"]
    return answer

# Run one of the repair tools for the Claude app and answer as JSON text
def run(name, arguments):
    component = arguments.get("component", "")

    # Each tool by name
    if name == "health":
        return json.dumps(health_report(component))
    elif name == "logs":
        return json.dumps(read_logs(arguments.get("lines"), component, arguments.get("level")))
    elif name == "config_check":
        return json.dumps(config_check())
    elif name == "refresh":
        return json.dumps(run_fix("refresh", component, CAN_REFRESH, lambda part: REFRESH[part]()))
    elif name == "restart":
        return json.dumps(run_fix("restart", component, CAN_RESTART,
                                  lambda part: restart_loop(part) if part in LOOPS else RESTART[part]()))
    elif name == "clear_cache":
        return json.dumps(run_fix("clear_cache", component, CAN_CLEAR, clear_cache))
    raise ValueError(f"no repair tool called {name}")

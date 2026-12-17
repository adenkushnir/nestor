# John's cards as a fixed set of card types (Timer, Study timer, Alarm, Buses, Trains, Trip, Weather, Clock,
# Countdown, Scores, List, Package, Custom), each defined once in TYPES: its name, size, slot, colour, the answers it
# can't work without (with John's question and the tap choices for each), and where its data comes from. A card is
# asked for by voice or by tapping its tile; whatever it still needs, the code works out and asks for one question at a
# time (shown on the wall's asking screen while John says it), and a tap or a spoken answer fills it in. Filled cards
# stay up until closed (at most 3 hours); a Timer, Alarm or Study timer only hides when closed and goes blank when what
# it shows ends. Quick picks save a filled-in card's answers on its type, one tap to fill it again.
import datetime
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from nestor import campus_buses
from nestor import datebook
from nestor import health
from nestor import study
from nestor import timers
from nestor import wall_cards
from nestor import wall_live
from nestor import weather
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
from nestor.when import parse_clock
from nestor.when import parse_day
STATE_PATH = os.path.join(DATA_DIR, "card_types.json")
OLD_CARDS_BACKUP = os.path.join(DATA_DIR, "wall_cards.before-card-types.json")
ASK_SECONDS = 8  # how long John waits for each answer
ASKING_GIVES_UP = 120  # an asking screen nobody answers goes after this long (seconds), even without John
UP_HOURS = 3  # a filled card closes by itself after this long
LOOP_SECONDS = 30
CHOICES = 4  # grey choice buttons on the asking screen, at most
RECENT_KEPT = 6  # recent answers kept per type, for its choices
TYPES = {
    "timer": {"name": "Timer", "size": "small", "slot": "top_right", "colour": "#8bdc5c", "live": True,
              "asks": [{"key": "length", "question": "How long, boss?"}], "optional": ["label"]},
    "study": {"name": "Study timer", "size": "sheet", "slot": "", "colour": "#b8a6ff", "live": True,
              "asks": [{"key": "focus", "question": study.QUESTIONS["focus"]},
                       {"key": "break", "question": study.QUESTIONS["break"]},
                       {"key": "start", "question": study.QUESTIONS["start"]},
                       {"key": "end", "question": study.QUESTIONS["end"]}]},
    "alarm": {"name": "Alarm", "size": "small", "slot": "top_right", "colour": "#ffbe6a", "live": True,
              "asks": [{"key": "time", "question": "What time, boss?"}], "optional": ["label", "days"]},
    "buses": {"name": "Buses", "size": "medium", "slot": "trains", "colour": "#ff5a6e",
              "asks": [{"key": "stop", "question": "Which stop, boss?"}, {"key": "route", "question": "Which route?"}],
              "optional": ["layout"]},
    "trains": {"name": "Trains", "size": "medium", "slot": "trains", "colour": "#5adbea", "asks": []},
    "trip": {"name": "Trip", "size": "wide", "slot": "next", "colour": "#5ad6a8", "asks": [], "optional": ["plan"]},
    "weather": {"name": "Weather", "size": "medium", "slot": "trains", "colour": "#9fd8ff", "asks": [],
                "optional": ["place"]},
    "clock": {"name": "Clock", "size": "small", "slot": "bottom_right", "colour": "#f2a7d8",
              "asks": [{"key": "city", "question": "Which city, boss?"}]},
    "countdown": {"name": "Countdown", "size": "small", "slot": "bottom_right", "colour": "#ff9b73",
                  "asks": [{"key": "what", "question": "Count down to what, boss?"},
                           {"key": "date", "question": "What date is that, boss?"}]},
    "scores": {"name": "Scores", "size": "small", "slot": "bottom_right", "colour": "#ff5a6e",
               "asks": [{"key": "team", "question": "Which team, boss?"},
                        {"key": "league", "question": "Which one, boss?"}]},
    "list": {"name": "List", "size": "side", "slot": "", "colour": "#ffe08a",
             "asks": [{"key": "list", "question": "Which list, boss?"}]},
    "package": {"name": "Package", "size": "small", "slot": "bottom_right", "colour": "#d9a46c", "asks": []},
    "custom": {"name": "Custom", "size": "medium", "slot": "trains", "colour": "#cfd8e6",
               "asks": [{"key": "what", "question": "What should it show, boss?"}], "optional": ["spec"]},
}
LISTS = {"assignments": "Assignments", "bills": "Bills", "packages": "Packages", "trips": "Trips", "todos": "To do"}
LEAGUE_NAMES = {"nba": "NBA", "wnba": "WNBA", "ncaab": "College basketball", "nfl": "NFL",
                "ncaaf": "College football", "mlb": "MLB", "nhl": "NHL", "mls": "MLS", "epl": "Premier League"}
HOLIDAYS = {"new year's day": (1, 1), "new years day": (1, 1), "new year's eve": (12, 31), "new years eve": (12, 31),
            "new year": (1, 1), "valentine's day": (2, 14), "valentines day": (2, 14), "halloween": (10, 31),
            "christmas": (12, 25), "christmas eve": (12, 24), "christmas day": (12, 25), "july 4th": (7, 4),
            "fourth of july": (7, 4), "independence day": (7, 4), "st patrick's day": (3, 17)}
LENGTH_UNITS = {"second": 1, "sec": 1, "s": 1, "minute": 60, "min": 60, "m": 60, "hour": 3600, "hr": 3600, "h": 3600}
WORD_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
                "forty-five": 45, "sixty": 60, "ninety": 90}
STREET_FROM = "College Avenue Student Center"  # the street layout's first stop (College Ave's own design)
lock = threading.Lock()
asking = None  # the card John is asking for: {"type", "answers", "key", "question", "problem", "by", "at", ...}
tapped = threading.Event()  # set when a tap answered (or cancelled) while John may be listening
tap_result = None  # what the last tap did ({"ask"} or {"made", "said"}), for John to say
tap_listeners = []  # called when a tap answers (John stops talking)
wants_john = threading.Event()  # set when a tile was tapped: John says its question out loud and listens
wall_source = None  # the wall's own data (trains, trips), set by the server
fills = {}  # each up card's latest data: type → {"data", "at", "error"}
seen_timers = set()  # timer and alarm ids the cards have seen, so a new one opens its card again
timers_known = False  # set once the timers on at the start have been seen (they don't reopen a closed card)
listeners = [wall_live.poke]  # called when anything about the cards changes (the wall's live feed first)
log = logging.getLogger(__name__)

# Tell the listeners that the cards changed
def tell_listeners():
    # Each listener, once
    for listener in listeners:
        listener()

# The saved state: which cards are up and their answers, the quick picks, recent answers, and extra packages
def read_state():
    saved = read_json(STATE_PATH, {})
    return {"up": saved.get("up") or {}, "picks": saved.get("picks") or {}, "recent": saved.get("recent") or {},
            "packages": saved.get("packages") or [], "moved": bool(saved.get("moved"))}

# Save the state and tell the wall
def write_state(state):
    write_json(STATE_PATH, state)
    tell_listeners()

# Read a timer's length ("30 seconds", "10 min", "an hour and a half", "1:30", "90" in minutes); seconds, or None
def parse_length(text):
    words = str(text or "").lower().replace("-", " ").replace(",", " ").strip()
    words = re.sub(r"\bhalf an hour\b", "30 minutes", words)
    words = re.sub(r"\b(an|one) hour and a half\b", "90 minutes", words)
    words = " ".join(str(WORD_NUMBERS.get(word, word)) for word in words.split())
    clock = re.fullmatch(r"(\d+):(\d{2})", words)

    # "1:30" is minutes and seconds; a bare number is minutes; otherwise each number with its unit
    if clock:
        return int(clock.group(1)) * 60 + int(clock.group(2))
    elif re.fullmatch(r"\d+(\.\d+)?", words):
        return round(float(words) * 60)
    total = 0

    # Each number and the unit after it
    for number, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]+)", words):
        size = next((seconds for name, seconds in LENGTH_UNITS.items() if unit.rstrip("s") == name or unit == name),
                    None)

        # Only real units count
        if size:
            total += float(number) * size
    return round(total) if total > 0 else None

# A length as a pick or a card names it: "30 seconds", "10 min", "1 h 30 min"
def length_name(seconds):
    # Seconds, minutes, or hours and minutes
    if seconds < 60:
        return f"{seconds} seconds"
    elif seconds < 3600:
        return f"{round(seconds / 60)} min"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"

# A clock time as the cards write it: "7:30 AM"
def clock_words(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

# A date as Nestor reads it, from "Dec 31", "12/31", "2026-12-31", "friday" or "tomorrow"; None when it isn't one
def parse_date(text, today):
    words = str(text or "").lower().replace(",", " ").strip()
    words = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", words)

    # The whole thing as a day, or the first two words ("december 31 2026")
    for tried in (words, " ".join(words.split()[:2])):
        # Day words Nestor's parser knows
        try:
            found = parse_day(tried, today)
        except ValueError:
            found = None

        # The first that reads
        if found:
            return found
    return None

# The next date a known day falls on ("christmas", "new year's eve"), from today
def holiday_date(words, today):
    plain = words.lower().replace("’", "'").strip()
    month_day = next((date for name, date in sorted(HOLIDAYS.items(), key=lambda item: -len(item[0]))
                      if name in plain), None)

    # Not one of the known days
    if not month_day:
        return None
    found = datetime.date(today.year, *month_day)
    return found if found >= today else datetime.date(today.year + 1, *month_day)

# The date of something to count down to: a known day, a Datebook plan whose title has the words, or a small web
# look-up; None when none of them knows
def find_date(words, now):
    today = now.date()
    known = holiday_date(words, today) or parse_date(words, today)

    # A known day, then Datebook, then the web
    if known:
        return known

    # A plan in Datebook
    try:
        return datetime.date.fromisoformat(wall_cards.plan_values({"plan": words}, now)["start"][:10])
    except (ValueError, KeyError):
        pass
    return web_date(words, now)

# Ask a small web look-up for the date of something ("the Super Bowl"), counting toward the cards' daily cap; None when
# it can't say
def web_date(words, now):
    client = wall_cards.claude()

    # Without Nestor's key there's no look-up
    if not client:
        return None

    # The web look-ups share the wall cards' daily cap
    with wall_cards.lock:
        store = wall_cards.read_store()
        allowed = wall_cards.count_web(store, now)
        wall_cards.write_store(store)

    # Over today's cap, or a look-up that fails, knows nothing
    if not allowed:
        return None

    # A look-up that fails knows nothing
    try:
        found = wall_cards.web_values({"ask": f"Today is {now.date().isoformat()}. When is the next {words}?",
                                       "fields": {"date": "its date as YYYY-MM-DD"}}, client) or {}
        return datetime.date.fromisoformat(str(found.get("date") or "")[:10])
    except Exception as error:
        log.info("No date found on the web for %s: %s", words, error)
        return None

# The leagues a team plays in ("rutgers" → ncaab, ncaaf...), from the free scoreboards' team lists
def team_leagues(team):
    return [league for league in wall_cards.SCOREBOARDS if wall_cards.find_team(league, team.lower())]

# A place's report for the Clock: its name and how far its clock is from home's (minutes); raises for an unknown city
def city_clock(city, now):
    found = weather.report(city, "fahrenheit", now)
    there = weather.place_now(found, now)
    offset = round((there - now).total_seconds() / 900) * 15  # time zones move in quarter hours
    return {"city": found["place"].split(",")[0], "offset": offset}

# Check a card's answers and fill in what can be worked out: returns (answers, the key still missing or "", what was
# wrong with an answer or ""). Only answers the card can't work without are ever missing.
def check(kind, answers, now):
    answers = {key: str(value).strip() for key, value in (answers or {}).items() if str(value or "").strip()}
    today = now.date()

    # Each type checks its own answers
    if kind == "timer":
        seconds = parse_length(answers.get("length")) if answers.get("length") else None

        # A length that can't be read is asked again
        if answers.get("length") and not seconds:
            return answers, "length", f"I didn't get how long {answers.pop('length')} is."
        elif not seconds:
            return answers, "length", ""
        answers["length"] = str(seconds)
    elif kind == "alarm":
        clock = parse_clock(answers.get("time", "")) if answers.get("time") else None

        # A time that can't be read is asked again
        if answers.get("time") and not clock:
            return answers, "time", f"I didn't get the time {answers.pop('time')}."
        elif not clock:
            return answers, "time", ""
        answers["time"] = clock.strftime("%H:%M")
    elif kind == "buses":
        # The stop first: a real one
        if not answers.get("stop"):
            return answers, "stop", ""
        found = campus_buses.stop_name(answers["stop"])

        # A stop that doesn't exist is asked again
        if not found:
            return answers, "stop", f"There's no stop called {answers.pop('stop')}."
        answers["stop"] = found
        routes = campus_buses.routes_at(found)
        route = answers.get("route", "").lower().replace("route", "").strip()

        # Then the route: one that calls there, or any
        if route in ("any", "all", "every", "any route", "all routes"):
            answers["route"] = "any"
        elif not route and len(routes) == 1:
            answers["route"] = routes[0]
        elif not route:
            return answers, "route", ""
        elif route not in [name.lower() for name in routes]:
            answers.pop("route")
            return answers, "route", f"The {route.upper()} doesn't stop at {found}."
        else:
            answers["route"] = next(name for name in routes if name.lower() == route)
    elif kind == "clock":
        # A city that the weather service knows
        if not answers.get("city"):
            return answers, "city", ""

        # An unknown city is asked again
        try:
            answers.update(city_clock(answers["city"], now))
        except Exception:
            return answers, "city", f"I don't know a city called {answers.pop('city')}."
        answers["offset"] = str(answers["offset"])
    elif kind == "countdown":
        # What it counts to, then its date (worked out when it can be)
        if not answers.get("what"):
            return answers, "what", ""
        given = parse_date(answers["date"], today) if answers.get("date") else None

        # A date said that can't be read is asked again
        if answers.get("date") and not given:
            return answers, "date", f"I didn't get the date {answers.pop('date')}."
        found = given or find_date(answers["what"], now)

        # Nothing knows it: ask for the date
        if not found:
            return answers, "date", ""
        answers["date"] = found.isoformat()
    elif kind == "scores":
        # The team, then its league when the name fits more than one
        if not answers.get("team"):
            return answers, "team", ""
        league = answers.get("league", "").lower()
        league = next((key for key, name in LEAGUE_NAMES.items() if league in (key, name.lower())), league)
        leagues = team_leagues(answers["team"])

        # No such team, more than one league, or the league given
        if not leagues:
            return answers, "team", f"I can't find a team called {answers.pop('team')}."
        elif league in leagues:
            answers["league"] = league
        elif len(leagues) == 1:
            answers["league"] = leagues[0]
        else:
            answers.pop("league", None)
            return answers, "league", ""
    elif kind == "list":
        wanted = answers.get("list", "").lower()
        found = next((key for key, name in LISTS.items() if wanted and (wanted in (key, name.lower()) or
                                                                        wanted.rstrip("s") in key)), "")

        # A list Datebook has
        if wanted and not found:
            return answers, "list", f"There's no list called {answers.pop('list')}."
        elif not found:
            return answers, "list", ""
        answers["list"] = found
    elif kind == "custom":
        # Custom needs what to show (John turns it into a card)
        if not answers.get("spec") and not answers.get("what"):
            return answers, "what", ""
    elif kind == "study":
        return answers, "", ""
    return answers, "", ""

# The tap choices for a question: [{"label", "value"}], at most 4, only real ones (stops near home and recent ones,
# routes that call at the stop, Datebook's lists, the leagues a team plays in...)
def choices(kind, key, answers, now):
    state = read_state()
    recent = [{"label": value, "value": value} for value in state["recent"].get(f"{kind}.{key}") or []]
    found = []

    # Each question its own choices
    if kind == "timer":
        found = [{"label": name, "value": name} for name in ("1 min", "5 min", "10 min", "30 min")]
    elif kind == "alarm":
        found = [{"label": clock_words(datetime.datetime.combine(now.date(), datetime.time(hour))),
                  "value": f"{hour:02d}:00"} for hour in (6, 7, 8, 9)]
    elif kind == "buses" and key == "stop":
        home = home_spot()
        near = campus_buses.nearest_stops(home) if home else []
        found = recent + [{"label": name, "value": name} for name in near]
    elif kind == "buses":
        found = [{"label": name, "value": name} for name in coming_routes(answers.get("stop", ""), now)][
            :CHOICES - 1] + [{"label": "Any route", "value": "any"}]
    elif kind == "clock":
        found = recent
    elif kind == "scores" and key == "team":
        found = recent
    elif kind == "scores":
        found = [{"label": LEAGUE_NAMES[league], "value": league} for league in team_leagues(answers.get("team", ""))]
    elif kind == "list":
        found = [{"label": name, "value": key_name} for key_name, name in LISTS.items()]
    elif kind == "countdown" and key == "what":
        found = recent
    elif kind == "study":
        found = study_choices(key, answers, now)
    unique = []

    # Each choice once, by its label
    for choice in found:
        # Only one of each
        if choice["label"].lower() not in [kept["label"].lower() for kept in unique]:
            unique.append(choice)
    return unique[:CHOICES]

# The Study timer's tap choices: lengths, "Now" and the next round times, ends a few hours on
def study_choices(key, answers, now):
    # Each question its own
    if key == "focus":
        return [{"label": f"{minutes} min", "value": str(minutes)} for minutes in (25, 45, 60)] + [
            {"label": "The usual", "value": "usual"}]
    elif key == "break":
        return [{"label": f"{minutes} min", "value": str(minutes)} for minutes in (5, 10, 15)]
    elif key == "start":
        half = (now + datetime.timedelta(minutes=30 - now.minute % 30)).replace(second=0, microsecond=0)
        return [{"label": "Now", "value": "now"}] + [{"label": clock_words(moment), "value": moment.strftime("%H:%M")}
                                                     for moment in (half, half + datetime.timedelta(minutes=30))]
    # A start that can't be read counts from now
    try:
        start = study.read_start(answers.get("start") or "now", now)
    except ValueError:
        start = None
    start = start if isinstance(start, datetime.datetime) else now
    return [{"label": clock_words(start + datetime.timedelta(hours=hours)),
             "value": (start + datetime.timedelta(hours=hours)).strftime("%H:%M")} for hours in (1, 2, 3, 4)]

# The routes at a stop, the ones coming soonest first (then the rest)
def coming_routes(stop, now):
    every = campus_buses.routes_at(stop)

    # The next buses decide the order; without them, the routes in name order
    try:
        coming = [bus["route"] for bus in campus_buses.next_buses(stop, "", now=now, count=12)["buses"]]
    except Exception:
        coming = []
    ordered = []

    # Each route once, soonest first
    for route in coming + every:
        # Only routes that call there, once each
        if route in every and route not in ordered:
            ordered.append(route)
    return ordered

# Home's spot (latitude, longitude) from the home location setting, or None
def home_spot():
    setting = str((wall_source.settings if wall_source else {}).get("home_location") or "")

    # A home that can't be found has no spot
    try:
        found = weather.find_location(setting) if setting else None
    except Exception:
        return None
    return (found["latitude"], found["longitude"]) if found else None

# What a filled-in card is called as a quick pick: "30 seconds", "LX at The Yard", "Tokyo"
def pick_name(kind, answers):
    stop = re.sub(r"\s*\(.*\)", "", answers.get("stop", ""))

    # Each type names itself from its main answer
    if kind == "timer":
        return length_name(int(answers.get("length") or 0)) if answers.get("length") else "Timer"
    elif kind == "alarm":
        return clock_words(datetime.datetime.combine(datetime.date.today(), parse_clock(answers["time"])))
    elif kind == "buses":
        return f"{answers['route']} at {stop}" if answers.get("route") not in (None, "", "any") else stop
    elif kind == "study":
        return f"{answers.get('focus')} and {answers.get('break')}"
    elif kind == "list":
        return LISTS.get(answers.get("list", ""), "List")
    found = answers.get("city") or answers.get("team") or answers.get("what") or answers.get("place") or answers.get(
        "plan")
    return str(found or TYPES[kind]["name"])[:30]

# The question asked for a key, with what was wrong with the last answer before it
def question_for(kind, key, problem):
    asked = next(item["question"] for item in TYPES[kind]["asks"] if item["key"] == key)
    return f"{problem} {asked}".strip()

# Ask for a card (by voice, a tile, a tap answer or a quick pick): the code works out what's still missing; returns
# {"ask": question, "choices"} while something is, else {"made": the card's name, "said": a short line}.
# by is "voice" (John is talking), "wall" (a tile was tapped) or "tap".
def request(kind, answers=None, by="voice", now=None):
    global asking
    now = now or datetime.datetime.now()

    # Only the card types there are
    if kind not in TYPES:
        raise ValueError(f"there's no {kind!r} card; use one of {', '.join(TYPES)} (custom when nothing fits)")
    merged = dict(asking["answers"]) if asking and asking["type"] == kind else {}
    merged.update({key: value for key, value in (answers or {}).items() if str(value or "").strip()})

    # The Study timer asks its own questions (it may already be running)
    if kind == "study":
        return request_study(merged, by, now)
    checked, missing, problem = check(kind, merged, now)

    # Something still missing: ask for it (one question at a time)
    if missing:
        question = question_for(kind, missing, problem)

        # One change to the asking at a time
        with lock:
            same = asking and asking["type"] == kind and asking["key"] == missing
            asking = {"id": uuid.uuid4().hex[:6], "type": kind, "answers": checked, "key": missing,
                      "question": question, "problem": problem, "by": by if not asking else asking["by"],
                      "at": now.isoformat(timespec="seconds"), "repeats": asking["repeats"] if same else 0,
                      "choices": choices(kind, missing, checked, now)}

        # A tile tapped: John says the question out loud
        if by == "wall":
            wants_john.set()
        tell_listeners()
        return {"ask": question, "choices": [choice["label"] for choice in asking["choices"]],
                "note": "Say the ask line as it is, then wait for the answer."}
    clear_asking()
    return make(kind, checked, now)

# The Study timer: running already (its card comes back), or its four answers asked for through the study session
def request_study(answers, by, now):
    global asking

    # A session already on just shows its card
    if study.is_running(study.saved_session(), now):
        clear_asking()
        study.change_session(card="show")
        return {"made": "Study timer", "said": "It's up, boss."}
    found = study.start_session(answers.get("focus", ""), answers.get("break", ""), answers.get("start", ""),
                                answers.get("end", ""), now=now)

    # Started, or something still missing
    if found.get("started"):
        clear_asking()
        remember(read_state(), "study", answers)
        return {"made": "Study timer", "said": f"{found.get('note', '')} {found['read_back']}".strip()}
    key = (found.get("missing") or ["focus"])[0]

    # One change to the asking at a time
    with lock:
        same = asking and asking["type"] == "study" and asking["key"] == key
        asking = {"id": uuid.uuid4().hex[:6], "type": "study", "answers": dict(answers), "key": key,
                  "question": found.get("ask") or study.QUESTIONS[key], "problem": "", "at": now.isoformat(
                      timespec="seconds"), "by": by if not asking else asking["by"],
                  "repeats": asking["repeats"] if same else 0, "choices": study_choices(key, answers, now)}

    # A tile tapped: John says the question out loud
    if by == "wall":
        wants_john.set()
    tell_listeners()
    return {"ask": asking["question"], "choices": [choice["label"] for choice in asking["choices"]],
            "note": "Say the ask line as it is, then wait for the answer."}

# Stop asking (the card closes on the asking screen, nothing is made)
def clear_asking():
    global asking

    # Only when there is one
    if asking:
        asking = None
        tell_listeners()

# Fill in a card from its checked answers: a timer or an alarm is set (on the one card of its kind), a custom card is
# made from John's spec, and anything else goes up with its answers; returns {"made", "said"}
def make(kind, answers, now):
    state = read_state()
    remember(state, kind, answers)

    # Timers and alarms are real ones; Custom is built from John's spec; the rest go up as they are
    if kind == "timer":
        added = timers.add_timer(int(answers["length"]), answers.get("label", ""), now)
        open_live(state, "timer", now)
        return {"made": "Timer", "said": f"{length_name(added['seconds'])} timer's on, boss.", "id": added["id"]}
    elif kind == "alarm":
        added = timers.add_alarm(answers["time"], answers.get("label", ""), "", answers.get("days", ""), now)
        open_live(state, "alarm", now)
        rings = timers.next_ring(added, now)
        return {"made": "Alarm", "said": f"Alarm set for {clock_words(rings)}.", "id": added["id"]}
    elif kind == "custom" and answers.get("spec"):
        return make_custom(answers["spec"], now)
    elif kind == "custom":
        return {"needs_spec": True, "note": "Build the card: call cards again with type custom and spec (a card as "
                                            "JSON, as the spec field says) for: " + answers["what"]}
    state["up"][kind] = {"answers": answers, "shown": now.isoformat(timespec="seconds"), "closed": False}
    write_state(state)
    refresh(kind, now)
    return {"made": TYPES[kind]["name"], "said": "It's up, boss."}

# Make the Custom card from a spec (John's or Claude Desktop's): always named Custom, replacing the last one
def make_custom(spec, now, allow_custom=False, made_by="john"):
    described = json.loads(spec) if isinstance(spec, str) else dict(spec)
    described["name"] = "Custom"
    described.setdefault("size", "medium")
    described.setdefault("kind", "other")
    made = wall_cards.make_card(described, made_by=made_by, now=now, allow_custom=allow_custom or bool(described.get(
        "asked")))
    wall_cards.show_card(made["id"], now=now)
    return {"made": "Custom", "said": "It's up, boss."}

# Open a Timer or Alarm card (a new timer brings a closed one back)
def open_live(state, kind, now):
    state["up"][kind] = {"answers": {}, "shown": now.isoformat(timespec="seconds"), "closed": False}
    write_state(state)

# Remember a card's main answers for its choices next time (most recent first)
def remember(state, kind, answers):
    keys = {"buses": ["stop"], "clock": ["city"], "scores": ["team"], "countdown": ["what"]}.get(kind, [])

    # Each answer worth remembering
    for key in keys:
        # Only answers that were given
        if answers.get(key):
            kept = state["recent"].get(f"{kind}.{key}") or []
            state["recent"][f"{kind}.{key}"] = ([answers[key]] + [value for value in kept if value != answers[key]])[
                :RECENT_KEPT]
    write_state(state)

# A tap on the asking screen: one of the grey choices answers the question (as saying it would)
def answer_tap(value, now=None):
    # Only while something's asked
    if not asking:
        return {"error": "nothing is being asked"}
    kind, key = asking["type"], asking["key"]
    return tap_done(request(kind, {key: value}, by="tap", now=now))

# After a tap answered: keep what it did for John, and cut him off so he says what comes next
def tap_done(result):
    global tap_result
    tap_result = result
    tapped.set()

    # Each listener (John)
    for listener in tap_listeners:
        listener()
    return result

# Spoken words while a card asks: a choice or quick pick said by name fills it in here; anything else goes to John's
# brain (None)
def answer_words(words, now=None):
    plain = str(words or "").lower().strip(" .!?,")

    # Only while something's asked
    if not asking or not plain:
        return None
    kind = asking["type"]
    pick = next((pick for pick in read_state()["picks"].get(kind) or [] if pick["name"].lower() == plain), None)
    choice = next((choice for choice in asking["choices"] if choice["label"].lower() == plain), None)

    # A quick pick, a choice, or neither
    if pick:
        return use_pick(pick["id"], now=now, by="voice")
    elif choice:
        return request(kind, {asking["key"]: choice["value"]}, by=asking["by"], now=now)
    return None

# A tile tapped in the card section: a card that asks nothing opens filled in; a Timer, Alarm or Study timer with
# something on comes back; anything else starts asking (John says the question)
def tile(kind, now=None):
    now = now or datetime.datetime.now()
    state = read_state()

    # Only the card types there are
    if kind not in TYPES:
        raise ValueError(f"there's no {kind!r} card")
    live_items = timer_items(kind, now) if kind in ("timer", "alarm") else []

    # Something on comes back; the rest is asked for
    if live_items:
        open_live(state, kind, now)
        return {"made": TYPES[kind]["name"]}
    elif kind == "study" and study.is_running(study.saved_session(), now):
        study.change_session(card="show")
        return {"made": "Study timer"}
    clear_asking()
    return request(kind, {}, by="wall", now=now)

# Fill a card in from one of its quick picks (by "tap" on the wall, or by "voice")
def use_pick(pick_id, now=None, by="tap"):
    found = find_pick(pick_id)

    # Only picks that exist
    if not found:
        raise ValueError("there's no such quick pick")
    kind, pick = found
    clear_asking()
    done = request(kind, dict(pick["answers"]), by=by, now=now)
    return tap_done(done) if by == "tap" else done

# The asking screen's Cancel: the card closes, nothing is made, and John stops
def cancel_asking():
    clear_asking()
    return tap_done({"cancelled": True, "said": ""})

# A quick pick by its id or name: (type, pick), or None
def find_pick(wanted):
    wanted = str(wanted or "").lower().strip()

    # Each type's picks
    for kind, picks in read_state()["picks"].items():
        # Each pick, by id or name
        for pick in picks:
            # The one asked for
            if wanted in (pick["id"], pick["name"].lower()):
                return kind, pick
    return None

# Save a card that's up as a quick pick on its type (the star); returns the pick
def save_pick(kind, name="", now=None):
    now = now or datetime.datetime.now()
    state = read_state()
    up = state["up"].get(kind) or {}
    answers = dict(up.get("answers") or {})

    # A timer saves its latest length, an alarm its next time; others their answers
    if kind in ("timer", "alarm"):
        items = timer_items(kind, now)

        # Nothing on, nothing to save
        if not items:
            raise ValueError(f"there's no {kind} on to save")
        answers = {"length": str(items[-1]["total"])} if kind == "timer" else {"time": items[0]["time"]}
    elif kind not in state["up"]:
        raise ValueError(f"the {TYPES[kind]['name']} card isn't filled in")
    pick = {"id": uuid.uuid4().hex[:6], "name": (name or pick_name(kind, answers))[:30], "answers": answers}
    state["picks"].setdefault(kind, []).append(pick)
    write_state(state)
    return pick

# Rename or delete a quick pick; returns what was done
def change_pick(wanted, action, name=""):
    state = read_state()

    # Each type's picks
    for kind, picks in state["picks"].items():
        found = next((pick for pick in picks if str(wanted).lower() in (pick["id"], pick["name"].lower())), None)

        # Not on this type
        if not found:
            continue
        elif action == "rename" and name.strip():
            found["name"] = name.strip()[:30]
        elif action == "delete":
            picks.remove(found)
        else:
            raise ValueError("a quick pick can be renamed (with a name) or deleted")
        write_state(state)
        return {"done": action, "pick": found["name"], "type": TYPES[kind]["name"]}
    raise ValueError("there's no such quick pick")

# Close a card: a Timer, Alarm or Study timer only hides (what it shows goes on); anything else goes back to blank
def close(kind, now=None):
    now = now or datetime.datetime.now()
    state = read_state()

    # The Study timer has its own Close; Custom is one of the old cards
    if kind == "study":
        return study.change_session(card="close")
    elif kind == "custom":
        wall_cards_close()
        return {"closed": "Custom"}
    elif kind in ("timer", "alarm") and kind in state["up"]:
        state["up"][kind]["closed"] = True
    else:
        state["up"].pop(kind, None)
        fills.pop(kind, None)
    write_state(state)
    return {"closed": TYPES[kind]["name"]}

# Close the Custom card on the wall (it's drawn like the old cards)
def wall_cards_close():
    wall_live.send("card_close", name="Custom")

# Stop one timer or alarm on its card (the others go on)
def stop_item(item_id):
    return {"stopped": timers.cancel(item_id)}

# The timers (kind "timer") or alarms ("alarm") still to come, soonest first, as their card shows them
def timer_items(kind, now):
    found = []

    # Each timer and alarm Nestor has
    for item in timers.timers_data(now)["items"]:
        rings = datetime.datetime.fromisoformat(item["rings"])

        # Only this card's kind, still to come (a snoozed alarm counts as a timer)
        if rings <= now or (item["kind"] == "timer" or item.get("snoozed")) != (kind == "timer"):
            continue
        elif kind == "timer":
            label = item["label"].capitalize() if item.get("label") else length_name(item.get("seconds") or 0)
            found.append({"id": item["id"], "label": label, "ends": item["rings"], "total": item.get("seconds") or 0})
        else:
            days = item.get("days")
            when = "Today, once" if rings.date() == now.date() else "Tomorrow, once" if (
                rings.date() - now.date()).days == 1 else f"{rings.strftime('%a')}, once"
            found.append({"id": item["id"], "clock": clock_words(rings)[:-3], "ampm": clock_words(rings)[-2:],
                          "time": rings.strftime("%H:%M"), "label": (item.get("label") or "").capitalize(),
                          "when": repeat_words(days) if days else when, "rings": item["rings"]})
    return sorted(found, key=lambda item: item.get("ends") or item.get("rings"))

# A repeating alarm's days in words: "Every day", "Weekdays", "Mon, Wed"
def repeat_words(days):
    # The usual sets have names
    if sorted(days) == list(range(7)):
        return "Every day"
    elif sorted(days) == list(range(5)):
        return "Weekdays"
    elif sorted(days) == [5, 6]:
        return "Weekends"
    return ", ".join(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day] for day in sorted(days))

# Fetch an up card's data now (buses, trains, the weather...), keeping the last good data when a fetch fails
def refresh(kind, now=None):
    now = now or datetime.datetime.now()
    up = read_state()["up"].get(kind)

    # Only cards that are up
    if not up:
        return

    # A failed fetch keeps the last data and says so
    try:
        data = fill(kind, up.get("answers") or {}, now)
        fills[kind] = {"data": data, "at": now.isoformat(timespec="seconds"), "error": ""}
    except Exception as error:
        log.info("The %s card didn't update: %s", kind, error)
        kept = fills.get(kind) or {"data": None, "at": ""}
        fills[kind] = dict(kept, error=str(error))
    tell_listeners()

# A card's data from its source, for the wall to draw
def fill(kind, answers, now):
    # Each type from its own source
    if kind == "buses":
        return bus_data(answers, now)
    elif kind == "trains":
        return wall_source.both_ways(now) if wall_source else {"ways": []}
    elif kind == "trip":
        return {"trip": wall_source.trip_card(answers.get("plan", ""), now) if wall_source else None}
    elif kind == "weather":
        return weather_data(answers.get("place", ""), now)
    elif kind == "clock":
        return {"city": answers.get("city", ""), "offset": int(answers.get("offset") or 0)}
    elif kind == "countdown":
        return {"what": answers.get("what", ""), "date": answers.get("date", "")}
    elif kind == "scores":
        found = wall_cards.scores_values({"league": answers["league"], "team": answers["team"]}, now)
        return {"teams": found.get("teams") or [], "status": found.get("status", ""), "live": found.get("live"),
                "empty": found.get("empty"), "next": found.get("next", ""), "last": found.get("last", ""),
                "team": answers["team"]}
    elif kind == "list":
        return list_data(answers.get("list", ""), now)
    elif kind == "package":
        return package_data(now)
    return {}

# The Buses card's data: the stop, the route, and the next buses with minutes to go, how late, and how many stops
# away each is (None when its position isn't known: the card hides that bus and keeps its minutes); the street layout
# also gets the two stops' spots and each bus's
def bus_data(answers, now):
    route = "" if answers.get("route") == "any" else answers.get("route", "")
    found = campus_buses.next_buses(answers["stop"], route, now=now, count=6)
    spots = campus_buses.bus_positions()
    buses = []

    # Each bus coming
    for bus in found["buses"]:
        due = bus["expected"]
        where = spots.get(bus.get("trip", "")) or {}
        buses.append({"route": bus["route"], "color": bus.get("color") or "", "due": due.isoformat(
            timespec="seconds"), "minutes": max(0, round((due - now).total_seconds() / 60)), "late": bus[
            "minutes_late"] if bus["live"] else 0, "live": bus["live"], "away": campus_buses.stops_away(bus, spots),
                      "spot": [where["lat"], where["lon"]] if where.get("lat") is not None else None})
    data = {"stop": found["stop"], "route": route, "buses": buses, "layout": answers.get("layout", "")}

    # The street layout knows where its two stops are
    if answers.get("layout") == "street":
        data.update(from_stop=STREET_FROM, from_spot=stop_spot(STREET_FROM), stop_spot=stop_spot(answers["stop"]))
    return data

# A stop's spot ([latitude, longitude]) by what was said, or None
def stop_spot(words):
    table = campus_buses.timetable() or {"stops": {}}
    name = campus_buses.stop_name(words)
    return next(([stop["lat"], stop["lon"]] for stop in table["stops"].values() if stop["name"] == name), None)

# The Weather card's data: the place, now, the day's high and low, and the temperature every 2 hours from now
def weather_data(place, now):
    setting = place or str((wall_source.settings if wall_source else {}).get("home_location") or "")
    unit = (wall_source.settings if wall_source else {}).get("temperature_unit", "fahrenheit")
    today = weather.forecast(setting, unit, now=now)
    hours = weather.hourly(setting, unit, now)[:13:2]
    return {"place": today["place"].split(",")[0], "home": not place, "temp": today["now"], "unit": today["unit"],
            "words": today["conditions"].capitalize(), "high": today["high"], "low": today["low"],
            "rain": today["rain_chance"], "hours": [{"hour": str(int(hour["time"][11:13]) % 12 or 12),
                                                    "temp": hour["temp"]} for hour in hours]}

# The List card's data: the list's name and its rows (crossed-off ones struck through), as the Lists screen has them
def list_data(key, now):
    from nestor import wall as wall_module  # Imported here only: the wall imports the cards
    snapshot = wall_module.readable(datebook.read_state(now), (wall_source.settings if wall_source else {}).get(
        "class_names"))
    columns = wall_module.lists_screen(snapshot.get("lists"), now, snapshot)["columns"]
    column = next((column for column in columns if column["key"] == key), {"rows": []})
    rows = column["rows"]
    return {"name": LISTS.get(key, "List"), "key": key, "rows": rows, "left": sum(1 for row in rows
                                                                                  if not row.get("crossed"))}

# The Package card's data: the next delivery from Datebook's packages (or a delivery moved over from an old card, with
# its note), or nothing coming
def package_data(now):
    today = now.date()
    found = []

    # Each package in Datebook still to come
    for item in (datebook.read_state(now).get("lists") or {}).get("packages") or []:
        day = datebook.read_moment(item.get("expected"))

        # Only ones expected today or later, not crossed off
        if day and day.date() >= today and not item.get("crossed"):
            found.append({"when": day, "title": item.get("title") or "", "carrier": carrier_name(item.get(
                "carrier") or ""), "note": "", "timed": len(item.get("expected") or "") > 10})

    # Deliveries moved over from the old cards, while their plan is still to come
    for extra in read_state()["packages"]:
        plan = wall_cards.plan_values({"plan": extra["plan"]}, now)

        # A plan that's gone or over is delivered
        if plan.get("empty") or not plan.get("start"):
            continue
        when = datetime.datetime.fromisoformat(plan["start"])

        # Only ones still to come today or later
        if when.date() >= today:
            found.append({"when": when, "title": extra.get("title") or plan["title"], "carrier": extra.get("carrier",
                                                                                                         ""),
                          "note": extra.get("note", ""), "timed": True})

    # Nothing coming
    if not found:
        return {"empty": True}
    first = min(found, key=lambda item: item["when"])
    day = first["when"].date()
    day_word = "Today" if day == today else "Tomorrow" if (day - today).days == 1 else first["when"].strftime(
        "%a, %b ") + str(day.day)
    when = f"{day_word} by {clock_words(first['when'])}" if first["timed"] else day_word
    return {"empty": False, "when": when, "title": first["title"], "carrier": first["carrier"], "note": first["note"],
            "more": len(found) - 1}

# A carrier as the cards write it: UPS stays, AMAZON reads Amazon
def carrier_name(carrier):
    return carrier if len(carrier) <= 4 else carrier.title()

# The cards up on the wall now, as the wall draws them: each with its type, size, slot, colour, data and answers.
# A Timer or Alarm is up while something's on and it isn't closed (a new one opens it again).
def up_cards(now):
    global timers_known
    state = read_state()
    found = []
    changed = False

    # Each type that may be up
    for kind, definition in TYPES.items():
        up = state["up"].get(kind)

        # Timers and alarms come from Nestor's own; the rest from their fills
        if kind in ("timer", "alarm"):
            items = timer_items(kind, now)
            new = {item["id"] for item in items} - seen_timers if timers_known else set()
            seen_timers.update(item["id"] for item in items)

            # A new one opens the card again; none left leaves it blank
            if new and (not up or up.get("closed")):
                up = state["up"][kind] = {"answers": {}, "shown": now.isoformat(timespec="seconds"), "closed": False}
                changed = True
            elif not items and up:
                state["up"].pop(kind)
                up, changed = None, True
            data = {"items": items}
            error = ""
        else:
            data = (fills.get(kind) or {}).get("data")
            error = (fills.get(kind) or {}).get("error", "")

        # Only cards up and showing (the Study timer and Custom draw themselves)
        if not up or up.get("closed") or kind in ("study", "custom"):
            continue
        found.append({"id": f"type-{kind}", "type": kind, "name": definition["name"], "kind": kind,
                      "size": definition["size"], "slot": definition["slot"], "colour": definition["colour"],
                      "data": data, "answers": up.get("answers") or {}, "error": error, "stays": "live",
                      "pieces": [], "updated": (fills.get(kind) or {}).get("at", "")})

    timers_known = True

    # Opened or emptied by a timer: saved quietly (the feed is being built now)
    if changed:
        write_json(STATE_PATH, state)
    return found

# Everything the wall needs about the cards: the types (for the card section), the cards up, the asking screen, and
# each type's quick picks
def wall_state(now=None):
    now = now or datetime.datetime.now()
    picks = {kind: [{"id": pick["id"], "name": pick["name"]} for pick in picks]
             for kind, picks in read_state()["picks"].items()}
    shown = None

    # The asking screen: the blank card with the answers so far, the question, the choices and the type's picks
    if asking:
        definition = TYPES[asking["type"]]
        shown = {"id": asking["id"], "type": asking["type"], "name": definition["name"], "size": definition["size"],
                 "colour": definition["colour"], "question": asking["question"], "key": asking["key"],
                 "answers": shown_answers(asking["type"], asking["answers"]), "choices": asking["choices"],
                 "picks": picks.get(asking["type"], [])}
    return {"types": [{"key": kind, "name": definition["name"], "colour": definition["colour"]}
                      for kind, definition in TYPES.items()], "up": up_cards(now), "asking": shown, "picks": picks}

# Answers as the blank card shows them while it asks ("The Yard", "LX", "10 min")
def shown_answers(kind, answers):
    shown = dict(answers)

    # Lengths and times read as the card writes them
    if kind == "timer" and answers.get("length"):
        shown["length"] = length_name(int(answers["length"]))
    elif kind == "buses" and answers.get("stop"):
        shown["stop"] = re.sub(r"\s*\(.*\)", "", answers["stop"])
    return shown

# What's being asked, in a line for John (so the answer goes to the right card), or ""
def describe_asking():
    # Only while something's asked
    if not asking:
        return ""
    given = ", ".join(f"{key} {value}" for key, value in asking["answers"].items() if key != "offset")
    return (f"The {TYPES[asking['type']]['name']} card on the wall is asking: \"{asking['question']}\""
            f"{f' (answers so far: {given})' if given else ''}. Pass the answer with the cards tool (action show, "
            f"type {asking['type']}).")

# The cards that are up, in a line for John ("what's up on the wall", "what's the score")
def describe_up(now=None):
    now = now or datetime.datetime.now()
    return [{"type": card["type"], "name": card["name"], "answers": card["answers"], "data": card["data"]}
            for card in up_cards(now)]

# The silence rule: John asks once more, then the card closes and nothing is made; returns the question to say again,
# or "" when it's time to close
def silence():
    global asking

    # Nothing asked, nothing to say
    if not asking:
        return ""
    elif asking["repeats"] < 1:
        asking["repeats"] += 1
        return asking["question"]
    clear_asking()
    return ""

# Move the old named cards over, once: back up the saved cards, then the 30-second timer and LX at the Yard become
# quick picks, College Ave a Buses pick with its street layout (a favourite), the FedEx card a delivery on the Package
# card (with its signature note); the old cards are marked moved (hidden), and deleted only when Aden says so
def move_old_cards(now=None):
    now = now or datetime.datetime.now()
    state = read_state()

    # Only once
    if state["moved"]:
        return []

    # The old cards are backed up first
    if os.path.exists(wall_cards.CARDS_PATH) and not os.path.exists(OLD_CARDS_BACKUP):
        shutil.copyfile(wall_cards.CARDS_PATH, OLD_CARDS_BACKUP)
    moved = []

    # One change to the old cards at a time
    with wall_cards.lock:
        store = wall_cards.read_store()

        # Each old card that has a new home
        for card in store["cards"]:
            name = card["name"].lower()
            source = card.get("source") or {}

            # Each kind of old card its own way
            if name == "30-second timer":
                add_pick(state, "timer", "30 seconds", {"length": "30"})
            elif name == "lx at the yard":
                add_pick(state, "buses", "LX at the Yard", {"stop": source.get("stop") or "The Yard",
                                                            "route": source.get("route") or "LX"})
            elif name == "college ave":
                add_pick(state, "buses", "College Ave", {"stop": "The Yard", "route": "any", "layout": "street"},
                         favourite=True)
            elif name == "weather":
                pass  # the Weather card is its home now
            elif source.get("type") == "plan" and "fedex" in name:
                state["packages"].append({"plan": source.get("plan") or card["name"], "title": "FedEx delivery",
                                          "carrier": "FedEx", "note": "needs your signature" if "signature" in name
                                          else ""})
            else:
                continue
            card["moved"] = True
            moved.append(card["name"])
        wall_cards.write_store(store)
    state["moved"] = True
    write_state(state)
    log.info("Moved the old cards over: %s", ", ".join(moved) or "none")
    return moved

# Add a quick pick to a type (once per name)
def add_pick(state, kind, name, answers, favourite=False):
    picks = state["picks"].setdefault(kind, [])

    # Only one of each name
    if name.lower() not in [pick["name"].lower() for pick in picks]:
        picks.append({"id": uuid.uuid4().hex[:6], "name": name, "answers": answers, "favourite": favourite})

# Delete the moved old cards (once Aden has seen the new ones); the backup stays
def delete_moved_cards():
    # One change to the old cards at a time
    with wall_cards.lock:
        store = wall_cards.read_store()
        gone = [card["name"] for card in store["cards"] if card.get("moved")]
        store["cards"] = [card for card in store["cards"] if not card.get("moved")]
        wall_cards.write_store(store)
    return gone

# Keeps the cards fresh: refreshes the up cards' data every 30 seconds, closes filled cards after 3 hours, and ends an
# asking screen nobody answered
class CardTypesScheduler:
    # Start the background loop (after moving the old cards over); the announcer and settings aren't needed, but are
    # taken like the other loops' so a repair restart can make a new one the same way
    def __init__(self, announcer=None, settings=None):
        self.stopped = False  # Set to end this loop, when a new one takes over (a restart)

        # The move only happens once; a failure is logged and tried next start
        try:
            move_old_cards()
        except Exception as error:
            log.warning("The old cards weren't moved over: %s", error)
        threading.Thread(target=self.run, name="card-types", daemon=True).start()

    # Every 30 seconds, as long as Nestor runs
    def run(self):
        # Runs as long as Nestor does
        while not self.stopped:
            # A failing round is logged and the loop goes on
            try:
                self.round(datetime.datetime.now())
                health.worked("card_types")
            except Exception as error:
                log.warning("Card types round failed: %s", error)
                health.failed("card_types", error)
            time.sleep(LOOP_SECONDS)

    # One round: close what's been up too long, end a forgotten asking screen, and fetch fresh data for the rest
    def round(self, now):
        state = read_state()
        changed = False

        # An asking screen nobody answered goes
        if asking and now - datetime.datetime.fromisoformat(asking["at"]) > datetime.timedelta(
                seconds=ASKING_GIVES_UP):
            clear_asking()

        # Each card that's up
        for kind, up in list(state["up"].items()):
            shown = datetime.datetime.fromisoformat(up["shown"])

            # Filled cards close after 3 hours (timers and alarms stay while they're on); the rest refresh
            if not TYPES[kind].get("live") and now - shown > datetime.timedelta(hours=UP_HOURS):
                state["up"].pop(kind)
                fills.pop(kind, None)
                changed = True
            elif not TYPES[kind].get("live") and not up.get("closed"):
                refresh(kind, now)

        # Saved only when something closed
        if changed:
            write_state(state)

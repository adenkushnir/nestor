# John's cards for the wall: cards built only from the wall's own pieces (big number, line, list, score, bar, clock,
# countdown, days until, timer), coloured by kind, fed by the board (clocks, countdowns, timers), Nestor's sources
# (weather anywhere, Datebook plans, free scoreboards) or a small Claude web search at a sensible pace (at most 100 a
# day, 3 live cards at once, stopping after 3 hours or when it's over). Every card is kept and named; unused ones go
# after 30 days unless they're favourites. Cards can pop up on a schedule or before a Datebook plan, with a soft
# chime, never at night. Ideas John couldn't make are kept for later.
import datetime
import json
import logging
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from nestor import datebook
from nestor import john_rules
from nestor import timers
from nestor import wall_live
from nestor import weather
from nestor.config import DATA_DIR
from nestor.config import load_secrets
from nestor.storage import read_json
from nestor.storage import write_json
CARDS_PATH = os.path.join(DATA_DIR, "wall_cards.json")
KIND_COLOURS = {"clock": "#5adbea", "live": "#ff5a6e", "countdown": "#ffbe6a", "timer": "#8bdc5c", "fact": "#52c0f6",
                "plan": "#b9a6ff", "weather": "#9fd8ff", "list": "#eef5ff", "other": "#eef5ff"}
PIECES = ("big", "line", "list", "score", "bar", "clock", "countdown", "days_until", "timer")
SOURCES = ("none", "weather", "plan", "scores", "web")
DAILY_WEB_CAP = 100  # web refreshes a day, across all cards
LIVE_AT_ONCE = 3  # live cards that refresh at the same time
LIVE_HOURS = 3  # a live card stops refreshing after this long
UNUSED_DAYS = 30  # a card nobody opened for this long goes, unless it's a favourite
HISTORY_DAYS = 7  # values kept for charts
FACT_SECONDS = 30  # a fact closes after this long
REFRESH_MODEL = "claude-haiku-5-5"  # the small model for repeated web look-ups
WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}
LOOP_SECONDS = 30
SCOREBOARDS = {"nba": "basketball/nba", "wnba": "basketball/wnba", "ncaab": "basketball/mens-college-basketball",
               "nfl": "football/nfl", "ncaaf": "football/college-football", "mlb": "baseball/mlb",
               "nhl": "hockey/nhl", "mls": "soccer/usa.1", "epl": "soccer/eng.1"}
SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard"
FIELD = re.compile(r"\{(\w+)\}")
lock = threading.Lock()
log = logging.getLogger(__name__)

# The saved cards: {"cards": [...], "ideas": [...], "web": {"day": "2026-11-30", "count": 12}}
def read_store():
    saved = read_json(CARDS_PATH, {})
    return {"cards": saved.get("cards") or [], "ideas": saved.get("ideas") or [],
            "web": saved.get("web") or {"day": "", "count": 0}}

# Save the cards
def write_store(store):
    write_json(CARDS_PATH, store)

# Find a card by its id or name (exact first, then a name containing the words); None when there's no such card
def find_card(store, wanted):
    wanted = str(wanted or "").strip().lower()
    exact = [card for card in store["cards"] if wanted in (card["id"], card["name"].lower())]
    partial = [card for card in store["cards"] if wanted and wanted in card["name"].lower()]
    return (exact or partial or [None])[0]

# A card John described (JSON text or a dict) checked and tidied: name, kind, size, pieces, source and pace; raises
# ValueError saying what's wrong
def check_spec(spec):
    spec = json.loads(spec) if isinstance(spec, str) else dict(spec or {})
    name = str(spec.get("name") or "").strip()
    kind = spec.get("kind") or "other"
    source = dict(spec.get("source") or {"type": "none"})
    pieces = spec.get("pieces") or []

    # The name, kind, pieces and source must all be ones the wall knows
    if not name:
        raise ValueError("a card needs a name")
    elif kind not in KIND_COLOURS:
        raise ValueError(f"kind must be one of {', '.join(KIND_COLOURS)}")
    elif not pieces or not isinstance(pieces, list):
        raise ValueError("a card needs at least one piece")
    elif source.get("type", "none") not in SOURCES:
        raise ValueError(f"source type must be one of {', '.join(SOURCES)}")

    # Each piece must be one of the kit's
    for piece in pieces:
        # Only the kit's pieces
        if not isinstance(piece, dict) or piece.get("type") not in PIECES:
            raise ValueError(f"each piece needs a type from {', '.join(PIECES)}")
    every = int(spec.get("every_minutes") or (0 if source.get("type", "none") == "none" else 2))
    return {"name": name[:40], "kind": kind, "size": "sheet" if spec.get("size") == "sheet" else "side",
            "pieces": pieces[:12], "source": source, "every": max(1, every) if source.get("type") != "none" else 0}

# Make a card (or update the one with that name, unless "new" asks for a second); returns it
def make_card(spec, made_by="john", new=False, now=None):
    now = now or datetime.datetime.now()
    card = check_spec(spec)

    # One change to the store at a time
    with lock:
        store = read_store()
        old = None if new else find_card(store, card["name"])

        # Update the old one in place, or add a new one (numbered when the name is taken)
        if old and old["name"].lower() == card["name"].lower():
            old.update({key: value for key, value in card.items() if key != "name"},  # its name stays as it was
                       updated=now.isoformat(timespec="seconds"), error="")
            made = old
        else:
            taken = {other["name"].lower() for other in store["cards"]}
            name, number = card["name"], 2

            # A free name for a second card
            while name.lower() in taken:
                name = f"{card['name']} {number}"
                number += 1
            made = dict(card, name=name, id=uuid.uuid4().hex[:8], made_by=made_by, values={}, history=[],
                        made=now.isoformat(timespec="seconds"), opened=now.isoformat(timespec="seconds"),
                        updated="", refreshed="", error="", favourite=False, schedules=[], live_until="")
            store["cards"].append(made)
        write_store(store)
    return made

# Change a saved card: rename it, (un)favourite it, delete it, or add or remove a schedule; returns the card (or what
# was deleted)
def change_card(wanted, action, value="", now=None):
    now = now or datetime.datetime.now()

    # One change to the store at a time
    with lock:
        store = read_store()
        card = find_card(store, wanted)

        # Only cards that exist
        if not card:
            raise ValueError(f"there's no card called {wanted}")
        elif action == "rename" and value.strip():
            card["name"] = value.strip()[:40]
        elif action in ("favourite", "unfavourite"):
            card["favourite"] = action == "favourite"
        elif action == "delete":
            store["cards"].remove(card)
        elif action == "schedule":
            card["schedules"].append(check_schedule(value))
        elif action == "unschedule":
            card["schedules"] = []
        else:
            raise ValueError(f"can't {action} a card")
        write_store(store)
    return card

# A schedule John described: {"at": "07:00", "days": "weekdays"} (a time, on days or every day) or {"plan": "flight",
# "before_minutes": 180} (before a Datebook plan whose title has those words); raises ValueError when it's neither
def check_schedule(value):
    schedule = json.loads(value) if isinstance(value, str) else dict(value or {})

    # A time of day, or a plan
    if schedule.get("at"):
        john_rules.clock_time(schedule["at"])  # raises for an odd time
        return {"at": schedule["at"], "days": str(schedule.get("days") or "")}
    elif schedule.get("plan"):
        return {"plan": str(schedule["plan"]), "before_minutes": int(schedule.get("before_minutes") or 60)}
    raise ValueError("a schedule needs at (HH:MM, with days) or plan (words of its title, with before_minutes)")

# Fill a piece's {field} slots from the card's latest values ("…" for one not known yet)
def filled(value, values):
    # Text has slots; lists are filled one by one; anything else stays
    if isinstance(value, str):
        return FIELD.sub(lambda match: str(values.get(match.group(1), "…")), value)
    elif isinstance(value, list):
        return [filled(item, values) for item in value]
    return value

# Return True if a live card's look-up has ended (the game is over) or its 3 hours are up
def live_over(card, now):
    until = card.get("live_until")
    return bool(card.get("values", {}).get("ended")) or bool(until and datetime.datetime.fromisoformat(until) < now)

# A card ready for the wall: its pieces filled in, its colour, and how long it stays up ("fact" closes after 30 s,
# "live" stays until it's over, "countdown" stays in its last hour, "timer" while it runs)
def wall_card(card, now=None):
    now = now or datetime.datetime.now()
    values = card.get("values") or {}
    pieces = [{key: filled(value, values) for key, value in piece.items()} for piece in card["pieces"]]
    stays = "fact"

    # How long it stays up, by kind
    if card["kind"] == "live" and not live_over(card, now):
        stays = "live"
    elif card["kind"] in ("countdown", "timer"):
        stays = card["kind"]
    return {"id": card["id"], "name": card["name"], "kind": card["kind"], "colour": KIND_COLOURS[card["kind"]],
            "size": card["size"], "pieces": pieces, "stays": stays, "favourite": card.get("favourite", False),
            "scheduled": bool(card.get("schedules")), "updated": card.get("refreshed", ""),
            "error": card.get("error", ""), "summary": summary(card)}

# A card's value in a few words, for its tile on the Cards screen and for John ("5:42 AM", "87–91", "11°")
def summary(card):
    values = card.get("values") or {}

    # The first piece that says something
    for piece in card["pieces"]:
        # Each kind of piece says itself its own way
        if piece["type"] == "big":
            return filled(f"{piece.get('text', '')}{piece.get('unit', '')}", values)
        elif piece["type"] == "score":
            return filled(f"{piece.get('left_score', '')}–{piece.get('right_score', '')}", values)
        elif piece["type"] in ("line", "countdown", "days_until", "clock", "timer"):
            return filled(piece.get("text") or piece.get("label") or piece["type"].replace("_", " "), values)
    return ""

# Every card ready for the wall, favourites first, then the most recently opened
def wall_cards(now=None):
    cards = read_store()["cards"]
    favourites = [card for card in cards if card.get("favourite")]
    others = sorted([card for card in cards if not card.get("favourite")], key=lambda card: card.get("opened", ""),
                    reverse=True)
    return [wall_card(card, now) for card in favourites + others]

# Show a card on the wall (and note when it was opened; a live one starts its 3 hours); returns it as the wall shows it
def show_card(wanted, chime=None, now=None):
    now = now or datetime.datetime.now()

    # One change to the store at a time
    with lock:
        store = read_store()
        card = find_card(store, wanted)

        # Only cards that exist
        if not card:
            raise ValueError(f"there's no card called {wanted}")
        card["opened"] = now.isoformat(timespec="seconds")

        # A live card refreshes for up to 3 hours from now
        if card["kind"] == "live":
            card["live_until"] = (now + datetime.timedelta(hours=LIVE_HOURS)).isoformat(timespec="seconds")
        write_store(store)
    refresh_card(card["id"], now=now)
    shown = wall_card(find_card(read_store(), card["id"]), now)
    wall_live.send("card", card=shown)

    # A card popping up by itself rings a soft chime
    if chime:
        chime()
    return shown

# Count one web refresh toward today's cap; returns False when today's 100 are used
def count_web(store, now):
    today = now.date().isoformat()

    # A new day starts the count again
    if store["web"].get("day") != today:
        store["web"] = {"day": today, "count": 0}

    # Over the cap, nothing more today
    if store["web"]["count"] >= DAILY_WEB_CAP:
        return False
    store["web"]["count"] += 1
    return True

# Today's weather somewhere: temp, words, high, low, rain chance and the unit
def weather_values(source, unit):
    found = weather.forecast(str(source.get("place") or ""), unit)
    return {"temp": found["now"], "words": found["conditions"].capitalize(), "high": found["high"],
            "low": found["low"], "rain": found["rain_chance"], "unit": f"°{found['unit']}", "place": found["place"]}

# A Datebook plan whose title has the words: title, start (for countdowns), when, place and its flight's status
def plan_values(source, now):
    words = [word for word in str(source.get("plan") or "").lower().split() if word]
    state = datebook.read_state(now)
    plans = [event for event in state.get("events") or []] + [plan for plan in state.get("waiting") or []]
    found = [plan for plan in plans if words and all(word in str(plan.get("title") or "").lower() for word in words)]
    coming = [plan for plan in found if datebook.read_moment(plan.get("start")) and
              datebook.read_moment(plan["start"]) > now - datetime.timedelta(hours=2)]

    # A plan that isn't there says so
    if not coming:
        raise ValueError(f"no plan in Datebook matches {source.get('plan')}")
    plan = min(coming, key=lambda item: item["start"])
    start = datebook.read_moment(plan["start"])
    flight = (plan.get("flight") or {}).get("text") if isinstance(plan.get("flight"), dict) else ""
    return {"title": plan.get("title") or "", "start": start.isoformat(timespec="minutes"),
            "when": f"{start.strftime('%a')} {start.hour % 12 or 12}:{start.minute:02d} "
                    f"{'AM' if start.hour < 12 else 'PM'}", "place": plan.get("place") or "", "status": flight or ""}

# Read a URL's JSON (None on any failure)
def fetch_json(url):
    # Any network problem means nothing
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Nestor"}), timeout=15) as reply:
            return json.loads(reply.read().decode())
    except (OSError, ValueError) as error:
        log.warning("Card look-up failed: %s", error)
        return None

# A game from a free public scoreboard: the two teams, their scores, its status ("Q3 4:12", "Final"), and whether it's
# live or over; raises when the team has no game on today's board
def scores_values(source):
    league = SCOREBOARDS.get(str(source.get("league") or "").lower())
    team = str(source.get("team") or "").lower()

    # Only leagues the scoreboard has
    if not league or not team:
        raise ValueError(f"scores need a league ({', '.join(SCOREBOARDS)}) and a team")
    board = fetch_json(SCOREBOARD_URL.format(league)) or {}

    # The team's game on the board
    for event in board.get("events") or []:
        competition = (event.get("competitions") or [{}])[0]
        sides = competition.get("competitors") or []
        names = " ".join(f"{side['team'].get('displayName', '')} {side['team'].get('abbreviation', '')}".lower()
                         for side in sides if side.get("team"))

        # Only the team's game
        if team not in names or len(sides) != 2:
            continue
        away = next((side for side in sides if side.get("homeAway") == "away"), sides[0])
        home = next((side for side in sides if side.get("homeAway") == "home"), sides[1])
        state = ((event.get("status") or {}).get("type") or {})
        return {"left": away["team"].get("shortDisplayName", ""), "right": home["team"].get("shortDisplayName", ""),
                "left_score": away.get("score", ""), "right_score": home.get("score", ""),
                "status": state.get("shortDetail", ""), "live": state.get("state") == "in",
                "ended": state.get("state") == "post"}
    raise ValueError(f"no {source.get('team')} game on today's scoreboard")

# A web look-up by the small model: the asked fields (and "ended") as JSON; None when the answer can't be read
def web_values(source, client):
    fields = dict(source.get("fields") or {})
    wanted = ", ".join(f'"{key}" ({meaning})' for key, meaning in fields.items())
    prompt = (f"{source.get('ask', '')}\nLook it up now on the web. Answer with only a JSON object with the keys "
              f"{wanted}, and \"ended\" (true when it's over or no longer changing). Short values; \"\" when unknown.")
    reply = client.messages.create(model=REFRESH_MODEL, max_tokens=800, tools=[WEB_SEARCH],
                                   messages=[{"role": "user", "content": prompt}])
    text = "".join(block.text for block in reply.content if getattr(block, "type", "") == "text")
    match = re.search(r"\{.*\}", text, re.S)
    return json.loads(match.group(0)) if match else None

# A Claude client for web refreshes (None without Nestor's key)
def claude():
    import anthropic  # Imported here only: it's only needed for web cards
    key = load_secrets().get("ANTHROPIC_API_KEY")
    return anthropic.Anthropic(api_key=key) if key else None

# Refresh a card's values from its source (web ones only while live, within the daily cap); errors are kept on the
# card ("couldn't update"), with its last values
def refresh_card(card_id, unit="fahrenheit", now=None):
    now = now or datetime.datetime.now()
    card = find_card(read_store(), card_id)

    # Nothing to refresh for cards without a source
    if not card or card["source"].get("type", "none") == "none":
        return
    source = card["source"]
    values, error = None, ""

    # Each source its own way; any failure keeps the last values
    try:
        if source["type"] == "weather":
            values = weather_values(source, unit)
        elif source["type"] == "plan":
            values = plan_values(source, now)
        elif source["type"] == "scores":
            values = scores_values(source)
        elif source["type"] == "web":
            store = read_store()
            client = claude()

            # Only within today's cap, with a key, while it isn't over
            if live_over(card, now) and card.get("refreshed"):
                return
            elif not client:
                raise ValueError("no Claude key for web look-ups")
            elif not count_web(store, now):
                raise ValueError("today's 100 web look-ups are used")
            write_store(store)
            values = web_values(source, client)
    except Exception as error_found:
        error = str(error_found)[:120]
        log.info("Card %r couldn't update: %s", card["name"], error)

    # Save what came back (and a week of history), or the error
    with lock:
        store = read_store()
        saved = find_card(store, card_id)

        # The card may have been deleted meanwhile
        if not saved:
            return
        stamp = now.isoformat(timespec="seconds")

        # New values, or the reason they didn't come
        if values:
            saved["values"] = values
            oldest = (now - datetime.timedelta(days=HISTORY_DAYS)).isoformat(timespec="seconds")
            saved["history"] = [entry for entry in saved.get("history", []) if entry[0] >= oldest] + [[stamp, values]]
            saved["refreshed"], saved["error"] = stamp, ""
        else:
            saved["error"] = error or "couldn't update"
        write_store(store)

# Keep an idea for a card John couldn't make (what was asked, what's missing)
def add_idea(asked, missing, now=None):
    now = now or datetime.datetime.now()

    # One change to the store at a time
    with lock:
        store = read_store()
        store["ideas"].append({"asked": asked, "missing": missing, "at": now.isoformat(timespec="seconds")})
        write_store(store)

# Remove cards nobody opened for 30 days, unless they're favourites; returns how many went
def clear_unused(now=None):
    now = now or datetime.datetime.now()
    oldest = (now - datetime.timedelta(days=UNUSED_DAYS)).isoformat(timespec="seconds")

    # One change to the store at a time
    with lock:
        store = read_store()
        kept = [card for card in store["cards"] if card.get("favourite") or card.get("opened", "") >= oldest]
        gone = len(store["cards"]) - len(kept)

        # Only a change is written
        if gone:
            store["cards"] = kept
            write_store(store)
    return gone

# The cards whose schedules are due this minute: time schedules on their days, and plan schedules whose plan is that
# many minutes away
def due_cards(now):
    due = []

    # Each card's schedules
    for card in read_store()["cards"]:
        # Each schedule it has
        for schedule in card.get("schedules") or []:
            # A time of day on its days, or a plan coming up
            if schedule.get("at"):
                said = str(schedule.get("days") or "").lower().strip()
                days = [] if said in ("", "every day", "daily") else john_rules.day_list(said)
                today = now.strftime("%a").lower()

                # Its minute, on one of its days
                if now.strftime("%H:%M") == john_rules.clock_time(schedule["at"]) and (not days or today in days):
                    due.append(card["name"])
            elif schedule.get("plan"):
                # A plan that isn't there just doesn't pop
                try:
                    start = datetime.datetime.fromisoformat(plan_values({"plan": schedule["plan"]}, now)["start"])
                except ValueError:
                    continue
                at = start - datetime.timedelta(minutes=schedule["before_minutes"])

                # Its minute, that long before the plan
                if at <= now < at + datetime.timedelta(minutes=1):
                    due.append(card["name"])
    return due

# Keeps the cards going in the background: refreshes the ones up on the wall when due (live web ones at most 3 at
# once), pops scheduled ones with a soft chime (never in quiet hours or the sleeping period; a plan's card waits for
# the morning while the plan is still to come), and clears unused cards once a day
class CardScheduler:
    # Start the background loop
    def __init__(self, announcer, settings):
        self.announcer = announcer
        self.unit = settings.get("temperature_unit", "fahrenheit")
        self.waiting = []  # plan cards held over the night: names
        self.cleared = None
        threading.Thread(target=self.run, name="wall-cards", daemon=True).start()

    # The soft chime on the speaker
    def chime(self):
        from nestor.sounds import play_sound  # Imported here only: sounds load the chime maker

        # A chime that can't play is only logged
        try:
            play_sound(self.announcer, "card")
        except Exception as error:
            log.info("Card chime didn't play: %s", error)

    # Refresh, pop and clear, every 30 seconds
    def run(self):
        # Runs as long as Nestor does
        while True:
            # A failing round is logged and the loop goes on
            try:
                self.round(datetime.datetime.now())
            except Exception as error:
                log.warning("Card round failed: %s", error)
            time.sleep(LOOP_SECONDS)

    # One round: refresh what's up, pop what's due, and clear unused cards once a day
    def round(self, now):
        up = wall_live.screen.get("card_ids") or []
        live_web = 0

        # Each card up on the wall that's due a refresh
        for card in read_store()["cards"]:
            last = card.get("refreshed")
            due = not last or now - datetime.datetime.fromisoformat(last) >= datetime.timedelta(
                minutes=card.get("every") or 0)

            # Only cards on the wall with a source, when due; web ones at most 3 at once
            if card["id"] not in up or not card.get("every") or not due:
                continue
            elif card["source"].get("type") == "web":
                live_web += 1

                # Past three, the rest wait
                if live_web > LIVE_AT_ONCE:
                    continue
            refresh_card(card["id"], self.unit, now)
        quiet = self.announcer.quiet_hours.is_quiet(now)

        # Scheduled cards pop with a chime, unless it's night (a plan's card waits for the morning)
        for name in due_cards(now):
            # Held over the night, or shown now
            if quiet:
                self.waiting.append(name)
            else:
                show_card(name, self.chime, now)

        # Held plan cards show once the night is over
        if self.waiting and not quiet:
            # Each one held
            for name in self.waiting:
                show_card(name, self.chime, now)
            self.waiting = []

        # Unused cards are cleared once a day
        if self.cleared != now.date():
            self.cleared = now.date()
            clear_unused(now)

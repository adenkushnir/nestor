# John's cards for the wall: cards built only from the wall's own generic pieces (big number, line, list, rows, score,
# bar, clock, countdown, days until, timer), coloured by kind, at any size (small, medium or wide in a slot, the side
# card or the whole sheet), fed by the board (clocks, countdowns, timers), Nestor's sources (weather anywhere,
# Datebook plans, free scoreboards, Rutgers buses, any free public JSON feed) or a small Claude web search at a
# sensible pace (at most 100 a day, 3 live cards at once, stopping after 3 hours or when it's over). Any card can show
# a status, pop up by itself while a field says yes, and show other pieces when its source has nothing. Every card is
# kept and named; unused ones go after 30 days unless they're favourites. Cards can pop up on a schedule or before a
# Datebook plan, with a soft chime, never at night. Ideas John couldn't make are kept for later.
import datetime
import ipaddress
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import uuid
from nestor import health
from nestor import campus_buses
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
PIECES = ("big", "line", "list", "rows", "score", "bar", "clock", "countdown", "days_until", "timer", "chart",
          "picture", "custom")  # custom only from Claude Desktop, after Aden says yes
ROW_KEYS = ("text", "sub", "value", "icon", "warn", "bold")  # what a row of a rows piece can have
SIZES = ("small", "medium", "wide", "side", "sheet")
SLOTS = {"small": ("trains", "top_left", "top_right", "bottom_right"),
         "medium": ("trains", "top_right", "bottom_right"),
         "wide": ("next",)}  # where each slot size can go (the first unless the card says)
ROOM = {"small": 90, "medium": 165, "wide": 47}  # height (px) a slot card has for its pieces, under its label
BIGGER = {"small": "medium or side", "medium": "side", "wide": "small or side"}  # what to try when it doesn't fit
USUAL_ROWS = {"small": 4, "medium": 7, "wide": 3, "side": 12, "sheet": 12}  # rows a source's list shows unless "max"
SHOW_WHEN_MINUTES = 10  # a card that popped up by itself closes this long after its field says no
ICONS_AT_ONCE = 8  # icons (logos and such) downloaded for one card's refresh, at most
FEED_BYTES = 512 * 1024  # the most a feed may send
NO_WORDS = ("", "false", "no", "0", "none", "null", "off", "…")  # values that mean no
PAGE_DIR = os.path.join(os.path.dirname(__file__), "pages", "wall")  # the wall's page and the cards' kit
SLOT_BOXES = {"small": (321, 135), "medium": (321, 210), "wide": (436, 92)}  # slot cards' width and height (px)
RAIL_HEIGHT = 460  # the rail's height on the wall (px)
LATER_LEAST = 64  # Later today goes when it has less room than this (as on the wall)
RAIL_NAMES = {"days": "Later today", "trains": "Trains", "fencing": "Men's foil", "playing": "Now playing"}
DEFAULT_LAYOUT = {"rail": [["days", 469, 10, 321, 315], ["trains", 469, 335, 321, 135]], "clock": [16, 16, 437, 215],
                  "next": [16, 378, 437, 92]}  # the wall's layout for previews until the wall reports its own
PREVIEW_RULES = (":root", "*", ".screen", ".glass", ".glass::before", ".glass > *", ".pad", ".label", ".muted",
                 ".small", ".warn", ".shadow", ".row", ".bar", ".bar i", ".gelcard", ".gel", ".ghost")
IMAGES_DIR = os.path.join(DATA_DIR, "card_images")  # pictures downloaded for cards
PICTURE_BYTES = 1024 * 1024  # the biggest picture a card may use
PICTURE_KINDS = {b"\x89PNG": "png", b"\xff\xd8\xff": "jpg", b"GIF8": "gif", b"RIFF": "webp"}
CUSTOM_CHARACTERS = 20000  # the most code a custom piece may have
CHART_POINTS = 60  # points a chart draws, at most
HISTORY_POINTS = 100  # saved values custom code gets over the week, at most
SOURCES = ("none", "weather", "plan", "scores", "buses", "feed", "web")
BUS_COUNT = 4  # buses a stop's card shows unless it says otherwise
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
SCOREBOARD_GROUPS = {"ncaab": "50", "ncaaf": "80"}  # all of Division I (FBS for football), not just featured games
TEAMS_URL = "https://site.api.espn.com/apis/site/v2/sports/{}/teams?limit=1000"
SCHEDULE_URL = "https://site.api.espn.com/apis/site/v2/sports/{}/teams/{}/schedule"
team_ids = {}  # ESPN's team ids found by name: (league, words) → id
FIELD = re.compile(r"\{(\w+)\}")
FIELD_NAME = re.compile(r"^\{?(\w+)\}?$")  # a field named on its own, like "live" or "{live}"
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

# A card John described (JSON text or a dict) checked and tidied: name, kind, size and slot, pieces, source and pace,
# its status, what makes it pop up by itself and what it shows when its source has nothing; custom pieces only when
# allowed (Claude Desktop) and Aden said yes ("asked": true); raises ValueError saying what's wrong and what would do
def check_spec(spec, allow_custom=False):
    spec = json.loads(spec) if isinstance(spec, str) else dict(spec or {})
    name = str(spec.get("name") or "").strip()
    kind = spec.get("kind") or "other"
    size = str(spec.get("size") or "side").strip().lower()
    slot = str(spec.get("slot") or "").strip().lower()
    source = dict(spec.get("source") or {"type": "none"})
    pieces = spec.get("pieces") or []
    when_empty = spec.get("when_empty") or []
    show_when = field_name(spec.get("show_when"), "show_when")
    alert = field_name(spec.get("alert"), "alert")

    # The name, kind, size, slot, pieces and source must all be ones the wall knows
    if not name:
        raise ValueError("a card needs a name")
    elif "type" not in source and len(source) > 0:
        raise ValueError(f'source needs a "type": one of {", ".join(SOURCES)}, like {{"type": "buses", "stop": '
                         '"College Ave"}')
    elif source.get("type") == "buses" and not str(source.get("stop") or "").strip():
        raise ValueError('a buses source needs a "stop", like "College Ave"')
    elif source.get("type") == "feed" and not str(source.get("url") or "").startswith(("http://", "https://")):
        raise ValueError('a feed source needs a "url": a public JSON address (http or https)')
    elif source.get("type") == "feed" and not (isinstance(source.get("fields") or {}, dict) and
                                               isinstance(source.get("lists") or {}, dict) and
                                               (source.get("fields") or source.get("lists"))):
        raise ValueError('a feed source needs "fields" ({"price": "data.0.price"}) and/or "lists" ({"rows": '
                         '{"path": "items", "text": "name", "value": "price"}})')
    elif kind not in KIND_COLOURS:
        raise ValueError(f"kind must be one of {', '.join(KIND_COLOURS)}")
    elif size not in SIZES:
        raise ValueError(f'size must be one of {", ".join(SIZES)} (got "{size}")')
    elif slot and size not in SLOTS:
        raise ValueError(f'slot only goes with small, medium or wide cards; a {size} card has no slot (got "{slot}")')
    elif size in SLOTS and slot and slot not in SLOTS[size]:
        raise ValueError(f'a {size} card\'s slot must be one of {", ".join(SLOTS[size])} (got "{slot}")')
    elif not pieces or not isinstance(pieces, list):
        raise ValueError("a card needs at least one piece")
    elif not isinstance(when_empty, list):
        raise ValueError("when_empty must be a list of pieces, like the card's own")
    elif source.get("type", "none") not in SOURCES:
        raise ValueError(f"source type must be one of {', '.join(SOURCES)}")
    elif show_when and source.get("type", "none") in ("none", "web"):
        raise ValueError("show_when needs a free source (weather, plan, scores, buses or feed): web look-ups would "
                         "use up the 100 a day")
    elif when_empty and source.get("type", "none") == "none":
        raise ValueError("when_empty needs a source: it shows when the source has nothing")
    check_pieces(pieces, allow_custom and spec.get("asked") is True)
    check_pieces(when_empty, allow_custom and spec.get("asked") is True)
    check_fit(pieces[:12], size, "its pieces")
    check_fit(when_empty[:12], size, "its when_empty pieces")
    usual = {"none": 0, "buses": 1}.get(source.get("type", "none"), 2)  # buses every minute, others every 2
    every = int(spec.get("every_minutes") or usual)
    return {"name": name[:40], "kind": kind, "size": size, "slot": slot or SLOTS.get(size, ("",))[0],
            "pieces": pieces[:12], "source": source, "every": max(1, every) if source.get("type") != "none" else 0,
            "status": str(spec.get("status") or "")[:60], "alert": alert, "show_when": show_when,
            "when_empty": when_empty[:12]}

# A field named on its own ("live" or "{live}") for show_when and alert; "" when none; raises ValueError for anything
# else
def field_name(value, what):
    found = FIELD_NAME.match(str(value or "").strip())

    # Nothing given, or one field's name
    if not str(value or "").strip():
        return ""
    elif not found:
        raise ValueError(f'{what} must name one yes/no field of the source, like "live" (got "{value}")')
    return found.group(1)

# Each piece must be one of the kit's, and rows must be rows; custom code only from Desktop with Aden's yes, and not
# too long; raises ValueError saying what's wrong
def check_pieces(pieces, custom_ok):
    # Each piece in turn
    for piece in pieces:
        # Only the kit's pieces, as the kit takes them
        if not isinstance(piece, dict) or piece.get("type") not in PIECES:
            raise ValueError(f"each piece needs a type from {', '.join(PIECES)}")
        elif piece["type"] == "custom" and not custom_ok:
            raise ValueError("custom code needs Aden's OK first: ask him, then send \"asked\": true (Claude Desktop "
                             "only)")
        elif piece["type"] == "custom" and len(str(piece.get("html") or "")) > CUSTOM_CHARACTERS:
            raise ValueError(f"custom code must be under {CUSTOM_CHARACTERS} characters")
        elif piece["type"] == "custom" and not isinstance(piece.get("history_fields") or [], list):
            raise ValueError('history_fields must be a list of field names, like ["price"]')
        elif piece["type"] == "rows" and not (piece.get("from") or isinstance(piece.get("rows"), list)):
            raise ValueError('a rows piece needs "rows" (a list like [{"text": "Rutgers", "value": "{left_score}"}]) '
                             'or "from" (a list the source hands over)')
        elif piece["type"] == "rows" and any(not isinstance(row, dict) or set(row) - set(ROW_KEYS)
                                             for row in piece.get("rows") or []):
            raise ValueError(f"each row of a rows piece is an object with {', '.join(ROW_KEYS)}")

# How many rows or lines a rows or list piece shows at a size: the ones it was given, or from its source at most
# "max" (as many as the size usually holds)
def shown_count(piece, size):
    # Given ones, or the source's
    if piece.get("from"):
        return max(1, int(piece.get("max") or USUAL_ROWS[size]))
    return len(piece.get("rows" if piece["type"] == "rows" else "items") or [])

# How tall a piece is on a small, medium or wide card (px; custom code fills what's left and needs at least 40)
def piece_height(piece, size):
    kind = piece["type"]
    label = 18 if piece.get("label") else 0
    rows = 2 if kind == "score" else shown_count(piece, size) if kind in ("rows", "list") else 0

    # Each kind of piece its own way
    if kind in ("rows", "score") and size == "wide":
        return 36 * -(-rows // 3)  # side by side, three to a line
    elif kind in ("rows", "score"):
        return 34 * rows if rows <= 2 else 20 * rows
    elif kind == "list":
        return 19 * (-(-rows // 2) if size == "wide" else rows)  # wide cards put lines side by side in twos
    elif kind in ("big", "countdown", "days_until"):
        return 36 + label
    elif kind == "clock":
        return 56
    elif kind == "line":
        return 20
    elif kind == "bar":
        return 15 + (20 if piece.get("text") else 0)
    elif kind == "timer":
        return 67 + label
    elif kind == "chart":
        return 60 + label
    elif kind == "picture":
        return 70
    return 40

# Make sure a small, medium or wide card's pieces fit it; raises ValueError saying what they need and what would do
def check_fit(pieces, size, which):
    need = sum(piece_height(piece, size) for piece in pieces) + 3 * max(0, len(pieces) - 1)

    # Only slot cards have a fixed size
    if size in ROOM and need > ROOM[size]:
        raise ValueError(f"that won't fit a {size} card: {which} need about {need} px and a {size} card has "
                         f"{ROOM[size]} px. Drop a piece, show fewer rows (\"max\"), or make it {BIGGER[size]}")

# Raise ValueError unless an address is on the public internet (http or https, and not this house's network or the
# board itself), so a card can't make Nestor look around the home network
def check_public(url):
    parts = urllib.parse.urlsplit(str(url))

    # Only web addresses with a host
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("it needs an http or https address")

    # The host's addresses must all be public
    try:
        found = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError as error:
        raise ValueError(f"{parts.hostname} couldn't be found: {error}")

    # Each address the name leads to
    for address in found:
        # Nothing at home, on the board, or otherwise private
        if not ipaddress.ip_address(address.split("%")[0]).is_global:
            raise ValueError(f"{parts.hostname} isn't on the public internet")

# Follows a web address's redirects only to other public addresses
class PublicRedirects(urllib.request.HTTPRedirectHandler):
    # Check each address it's sent on to
    def redirect_request(self, request, reply, code, message, headers, new_url):
        check_public(new_url)
        return super().redirect_request(request, reply, code, message, headers, new_url)

# Read a public web address (at most limit bytes, plus one to tell when it's more); raises ValueError when it can't
def fetch_public(url, limit):
    check_public(url)
    opener = urllib.request.build_opener(PublicRedirects)

    # Network trouble is said in words
    try:
        with opener.open(urllib.request.Request(url, headers={"User-Agent": "Nestor"}), timeout=15) as reply:
            return reply.read(limit + 1)
    except OSError as error:
        raise ValueError(f"it couldn't be downloaded: {error}")

# The wall's address for a picture already downloaded for cards, or "" (nothing is downloaded here)
def saved_picture(url):
    url = str(url or "")
    name = uuid.uuid5(uuid.NAMESPACE_URL, url).hex[:16]

    # Already the wall's address, not a web address, or one fetched before
    if url.startswith("/wall/card-image/"):
        return url
    elif not url.startswith(("http://", "https://")) or not os.path.isdir(IMAGES_DIR):
        return ""
    found = [entry for entry in os.listdir(IMAGES_DIR) if entry.startswith(name)]
    return f"/wall/card-image/{found[0]}" if found else ""

# Download a picture for a card (http or https on the public internet, a real PNG, JPEG, GIF or WebP up to 1 MB) into
# data/, named by its address; returns the wall's address for it; raises ValueError when it isn't a usable picture
def fetch_picture(url):
    name = uuid.uuid5(uuid.NAMESPACE_URL, url).hex[:16]
    found = saved_picture(url)

    # Downloaded before: use it
    if found:
        return found

    # A picture that can't be fetched says so
    try:
        data = fetch_public(url, PICTURE_BYTES)
    except ValueError as error:
        raise ValueError(f"the picture couldn't be used: {error}")
    kind = next((ending for magic, ending in PICTURE_KINDS.items() if data.startswith(magic)), None)

    # Only real pictures, and not too big
    if not kind or (kind == "webp" and data[8:12] != b"WEBP"):
        raise ValueError("that address isn't a PNG, JPEG, GIF or WebP picture")
    elif len(data) > PICTURE_BYTES:
        raise ValueError("that picture is over 1 MB")
    os.makedirs(IMAGES_DIR, exist_ok=True)
    file_name = f"{name}.{kind}"
    with open(os.path.join(IMAGES_DIR, file_name), "wb") as saved:
        saved.write(data)
    return f"/wall/card-image/{file_name}"

# Download a card's own pictures and icons (the ones given as web addresses, not filled in from its source), so a bad
# one is refused before the card is made
def fetch_own_pictures(pieces):
    # Each piece, and each of its rows
    for piece in pieces:
        icons = [piece] + [row for row in piece.get("rows") or [] if isinstance(row, dict)]

        # Pictures have an address
        if piece["type"] == "picture" and piece.get("url"):
            piece["src"] = fetch_picture(piece["url"])

        # Icons with a fixed address (ones with a {field} come with the source's values)
        for owner in icons:
            # Only real addresses
            if owner.get("icon") and "{" not in str(owner["icon"]):
                owner["icon_src"] = fetch_picture(str(owner["icon"]))

# Make a card (or update the one with that name, unless "new" asks for a second; custom code only when allowed);
# pictures are downloaded first; returns it
def make_card(spec, made_by="john", new=False, now=None, allow_custom=False):
    now = now or datetime.datetime.now()
    card = check_spec(spec, allow_custom)
    fetch_own_pictures(card["pieces"] + card["when_empty"])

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

# Return True if a value means yes: true, a number other than 0, or any words but "", "false", "no", "0", "none"
def is_yes(value):
    # Yes and no, numbers, then words
    if isinstance(value, bool):
        return value
    elif isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().lower() not in NO_WORDS

# Return True if a live card's look-up has ended (the game is over, or there's none), or its 3 hours are up
def live_over(card, now):
    until = card.get("live_until")
    values = card.get("values") or {}
    over = bool(values.get("ended") or values.get("empty"))
    return over or bool(until and datetime.datetime.fromisoformat(until) < now)

# One row of a rows piece ready for the wall: text, sub and value filled in, warn and bold as yes or no, and its icon's
# picture (if it's been downloaded); a plain line of text becomes a row's text
def drawn_row(row, values, picture=None):
    row = row if isinstance(row, dict) else {"text": row}
    found = {key: filled("" if row.get(key) is None else str(row[key]), values) for key in ("text", "sub", "value")}

    # Warn and bold can be yes/no or a {field}
    for key in ("warn", "bold"):
        found[key] = is_yes(filled(row[key], values) if isinstance(row.get(key), str) else row.get(key))
    found["icon"] = row.get("icon_src") or (picture or saved_picture)(filled(str(row.get("icon") or ""), values))
    return found

# One piece ready for the wall: its {field} slots filled, a list's or rows' lines from the source (up to 12, with how
# many the card's size shows and how many there are in all), its icon's picture, a chart's points, custom code's values
def drawn_piece(piece, card, size, picture=None):
    values = card.get("values") or {}
    drawn = {key: filled(value, values) for key, value in piece.items() if key not in ("rows", "items")}
    shown = int(piece.get("max") or USUAL_ROWS.get(size, 12))

    # Each piece that needs more than its text
    if piece["type"] == "list":
        given = values.get(piece["from"]) if piece.get("from") else filled(piece.get("items") or [], values)
        given = given if isinstance(given, list) else []
        drawn.update(items=[str(item) for item in given[:USUAL_ROWS["side"]]], max=shown, total=len(given))
    elif piece["type"] == "rows":
        given = values.get(piece["from"]) if piece.get("from") else piece.get("rows")
        given = given if isinstance(given, list) else []
        drawn.update(rows=[drawn_row(row, values, picture) for row in given[:USUAL_ROWS["side"]]], max=shown,
                     total=len(given))
    elif piece["type"] in ("big", "line") and piece.get("icon"):
        drawn["icon"] = piece.get("icon_src") or (picture or saved_picture)(drawn["icon"])
    elif piece["type"] == "picture":
        drawn["src"] = piece.get("src") or (picture or saved_picture)(piece.get("url", ""))
    elif piece["type"] == "chart":
        drawn["points"] = chart_points(card.get("history") or [], piece.get("field", ""))
    elif piece["type"] == "custom":
        drawn["values"] = values
        drawn["history"] = custom_history(card.get("history") or [], piece.get("history_fields") or [])
    return drawn

# A card's week of saved values for custom code: [time, {field: value}], at most 100 spread evenly over the week (the
# newest always in), plain values only (text, numbers, yes/no), and only the fields asked for in history_fields if any
def custom_history(history, fields):
    step = max(1, -(-len(history) // HISTORY_POINTS))
    kept = []

    # Every step-th entry back from the newest
    for stamp, values in history[::-1][::step][:HISTORY_POINTS][::-1]:
        kept.append([stamp, {key: value for key, value in (values or {}).items()
                             if isinstance(value, (str, int, float, bool)) and (not fields or key in fields)}])
    return kept

# How long a card stays up: "live" while its show_when field says yes (and 10 minutes after) or a live card isn't
# over, "countdown" in its last hour, "timer" while it runs, else "fact" (30 seconds)
def stays_for(card, now):
    values = card.get("values") or {}
    hide_at = card.get("hide_at") or ""

    # Popped up by itself, live, or by kind
    if card.get("show_when") and (is_yes(values.get(card["show_when"])) or hide_at > now.isoformat()):
        return "live"
    elif card["kind"] == "live" and not live_over(card, now):
        return "live"
    elif card["kind"] in ("countdown", "timer"):
        return card["kind"]
    return "fact"

# A card ready for the wall: its pieces filled in (its when_empty pieces when the source has nothing), its size and
# slot, colour, status (a score's own when the card has none; alert when its yes/no field says so) and how long it
# stays up
def wall_card(card, now=None, picture=None):
    now = now or datetime.datetime.now()
    values = card.get("values") or {}
    size = card.get("size") or "side"
    empty = bool(values.get("empty")) and bool(card.get("when_empty"))
    pieces = [drawn_piece(piece, card, size, picture) for piece in (card["when_empty"] if empty else card["pieces"])]
    status = filled(card.get("status") or "", values)

    # A score's status goes in the label row when the card has none of its own
    if not card.get("status"):
        status = next((piece.get("status") or "" for piece in pieces if piece["type"] == "score"), "")
    return {"id": card["id"], "name": card["name"], "kind": card["kind"], "colour": KIND_COLOURS[card["kind"]],
            "size": size, "slot": card.get("slot") or SLOTS.get(size, ("",))[0], "pieces": pieces,
            "status": "" if status.strip() in ("", "…") else status,
            "alert": bool(card.get("alert")) and is_yes(values.get(card["alert"])), "stays": stays_for(card, now),
            "favourite": card.get("favourite", False), "scheduled": bool(card.get("schedules")),
            "updated": card.get("refreshed", ""), "error": card.get("error", ""), "summary": summary(card)}

# A chart's points from a card's history: [time, number] for one field, at most 60, spread evenly over the week
def chart_points(history, field):
    points = []

    # Each saved value that's a number
    for stamp, values in history:
        number = re.sub(r"[^\d.\-]", "", str((values or {}).get(field, "")))

        # Only numbers
        try:
            points.append([stamp, float(number)])
        except ValueError:
            continue
    step = max(1, -(-len(points) // CHART_POINTS))  # rounded up, so the points cover the whole week
    return points[::step][-CHART_POINTS:]

# A card's value in a few words, for its tile on the Cards screen and for John ("5:42 AM", "87–91", "11°")
def summary(card):
    values = card.get("values") or {}
    empty = bool(values.get("empty")) and bool(card.get("when_empty"))

    # The first piece that says something (of the when_empty ones while the source has nothing)
    for piece in card["when_empty"] if empty else card["pieces"]:
        # Each kind of piece says itself its own way
        if piece["type"] == "big":
            return filled(f"{piece.get('text', '')}{piece.get('unit', '')}", values)
        elif piece["type"] == "score":
            return filled(f"{piece.get('left_score', '')}–{piece.get('right_score', '')}", values)
        elif piece["type"] == "rows" and (rows := drawn_piece(piece, card, "side")["rows"][:2]):
            return " · ".join(f"{row['text']} {row['value']}".strip() for row in rows)
        elif piece["type"] in ("line", "countdown", "days_until", "clock", "timer"):
            return filled(piece.get("text") or piece.get("label") or piece["type"].replace("_", " "), values)
    return ""

# Every card ready for the wall (not the old ones moved to the card types), favourites first, then the most
# recently opened
def wall_cards(now=None):
    cards = [card for card in read_store()["cards"] if not card.get("moved")]  # moved ones wait to be deleted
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

# The wall's look, for previews: the page's own rules the cards use, the cards' kit (style and drawing), each cut down
# to what a preview needs so Claude Desktop's artifact stays small
def wall_look():
    page = open(os.path.join(PAGE_DIR, "index.html"), encoding="utf-8").read()
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", re.search(r"<style>(.*?)</style>", page, re.S).group(1))
    kept = "".join(f"{selector.strip()}{{{' '.join(body.split())}}}" for selector, body in rules
                   if selector.strip() in PREVIEW_RULES)
    kit_css = open(os.path.join(PAGE_DIR, "cardkit.css"), encoding="utf-8").read()
    kit_js = open(os.path.join(PAGE_DIR, "cardkit.js"), encoding="utf-8").read()
    kit_css = re.sub(r"/\*.*?\*/", "", kit_css, flags=re.S)
    kit_js = "\n".join(line.strip() for line in kit_js.splitlines() if line.strip() and not line.strip().startswith(
        "//"))
    return kept + " ".join(kit_css.split()), kit_js

# The wall's last reported layout when it's whole (its rail's cards, the clock and the Next card), else None
def usable_layout(layout):
    layout = layout if isinstance(layout, dict) else {}
    rail = layout.get("rail") if isinstance(layout.get("rail"), list) else []
    boxes = [layout.get("clock"), layout.get("next")] + [item[1:] if isinstance(item, list) else None for item in rail]

    # Every box must be four numbers, and the rail must have something in it
    if not rail or any(not isinstance(box, list) or len(box) != 4 for box in boxes):
        return None
    return layout

# A picture's address for a preview: the web address itself (the preview isn't on the wall's network)
def preview_picture(url):
    return str(url or "") if str(url or "").startswith(("http://", "https://")) else ""

# A card's values from its source for a preview: free sources are looked up once; web ones show "…"
def preview_values(card, now):
    # A failure just shows "…"
    try:
        return free_values(card["source"], "fahrenheit", now) or {}
    except Exception as error:
        log.info("Preview values not found: %s", error)
    return {}

# The rail's cards with room made for a slot card, the way the wall does it: [name, top, height] each (Later today
# takes what's left and goes when it's too squeezed; music, then men's foil step aside when there isn't room). A card
# already in the trains slot shows as the trains card; ones in the other slots as "Another card", unless this one
# takes their turn
def preview_rail(layout, slot, height):
    rail = [["trains" if item[0] == "slot:trains" else str(item[0]).replace("slot:", "other:"), item[4]]
            for item in layout["rail"]]
    names = [item[0] for item in rail]

    # The card's room goes where its slot is (a trains card takes the trains card's place, there or not)
    if slot in ("top_right", "bottom_right") and f"other:{slot}" in names:
        rail[names.index(f"other:{slot}")] = ["card", max(height, rail[names.index(f"other:{slot}")][1])]
    elif slot == "top_right":
        rail.insert(0, ["card", height])
    elif slot == "bottom_right":
        rail.append(["card", height])
    elif slot == "trains" and "trains" in names:
        rail[names.index("trains")] = ["card", height]
    elif slot == "trains":
        rail.insert(names.index("days") + 1 if "days" in names else 0, ["card", height])

    # Music, then men's foil step aside while the rail is too full (keeping Later today's least room, like the wall)
    for name in ("playing", "fencing"):
        fixed = sum(size + 10 for item, size in rail if item != "days") + (LATER_LEAST if "days" in names else -10)

        # Only while it doesn't fit
        if fixed > RAIL_HEIGHT and name in [item for item, size in rail]:
            rail = [entry for entry in rail if entry[0] != name]
    fixed = sum(size + 10 for item, size in rail if item != "days")
    rail = [[item, RAIL_HEIGHT - fixed if item == "days" else size] for item, size in rail]
    rail = [entry for entry in rail if entry[0] != "days" or entry[1] >= LATER_LEAST]
    placed, top = [], 10

    # Each card below the one before
    for item, size in rail:
        placed.append([item, top, size])
        top += size + 10
    return placed

# One option drawn on a picture of the 800x480 wall: the clock, the Next card and the rail (as the wall last reported
# them), with the card in its place; returns the wall's markup and where the card goes ([left, top, width, height], or
# None for the side card and the sheet)
def preview_wall(card, layout, now):
    size = card["size"]
    height = SLOT_BOXES.get(size, (0, 0))[1]
    rail = preview_rail(layout, card["slot"], height) if card["slot"] in ("trains", "top_right", "bottom_right") else \
        preview_rail(layout, "", 0)
    clock, nxt = layout["clock"], layout["next"]
    left = layout["rail"][0][1] if layout["rail"] else 469
    boxes = "".join(f'<div class="glass pad mockcard" style="left:{left}px;top:{top}px;height:{tall}px">'
                    f'<span class="label">{RAIL_NAMES.get(item, "Another card")}</span><i></i><i></i></div>'
                    for item, top, tall in rail if item != "card")
    spot = None

    # Where the card goes: its room in the rail, under the clock, over the Next card
    if size in SLOT_BOXES and card["slot"] in ("trains", "top_right", "bottom_right"):
        spot = [left, next(top for item, top, tall in rail if item == "card"), SLOT_BOXES[size][0], height]
    elif size in SLOT_BOXES and card["slot"] == "top_left":
        spot = [clock[0], min(clock[1] + clock[3] + 8, nxt[1] - 8 - height), SLOT_BOXES[size][0], height]
    elif size in SLOT_BOXES:
        spot = [nxt[0], nxt[1] + nxt[3] - height, nxt[2], height]
    hour = f"{now.hour % 12 or 12}:{now.minute:02d}"
    markup = (f'<div class="mockbg"></div><div class="mockclock shadow" style="left:{clock[0]}px;top:{clock[1]}px">'
              f'{hour}<small>{"AM" if now.hour < 12 else "PM"}</small><div>{now.strftime("%A, %B")} {now.day}</div>'
              f'</div>{boxes}<div class="gelcard mocknext" style="left:{nxt[0]}px;top:{nxt[1]}px;width:{nxt[2]}px;'
              f'height:{nxt[3]}px">Next · your next plan</div>')
    return markup, spot

# The preview for Claude Desktop's chat: one card on a picture of the 800x480 wall, or two or three layout options
# side by side (Option 1, 2, 3), drawn by the wall's own kit with the source's values looked up once, at its size and
# in its slot (the rail laid out as the wall last reported it); a page to show as an in-chat artifact, never published
def preview_html(specs, now=None, layout=None):
    now = now or datetime.datetime.now()
    specs = specs if isinstance(specs, list) else [specs]
    layout = layout or usable_layout(wall_live.screen.get("layout")) or DEFAULT_LAYOUT
    figures, cards = "", []

    # Each option on its own wall
    for number, spec in enumerate(specs[:3], 1):
        card = dict(check_spec(spec, allow_custom=True), id=f"option{number}", history=[], refreshed="", error="",
                    favourite=False, schedules=[])
        card["values"] = preview_values(card, now)
        shown = wall_card(card, now, preview_picture)
        markup, spot = preview_wall(shown, layout, now)
        place = f' style="left:{spot[0]}px;top:{spot[1]}px;width:{spot[2]}px;height:{spot[3]}px"' if spot else ""
        holder = f'<div class="cardholder{"" if spot else " full"}" data-option="{number - 1}"{place}></div>'
        title = f"Option {number}" if len(specs) > 1 else "On your wall"
        where = f"{shown['size']} in {shown['slot']}" if spot else shown["size"]
        figures += (f'<figure><figcaption>{title} · {where}</figcaption><div class="frame"><div class="screen">'
                    f'{markup}<div class="cardlayer">{holder}</div></div></div></figure>')
        cards.append(shown)
    style, kit = wall_look()
    data = json.dumps(cards).replace("</", "<\\/")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Wall card preview</title><style>{style}
html,body{{overflow:auto;cursor:auto;margin:0;background:#0d2a45;color:#eef5ff;
font-family:"Segoe UI",system-ui,sans-serif}}
body{{padding:16px}}.walls{{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}}
figure{{margin:0}}figcaption{{font-weight:700;margin-bottom:6px}}
.frame{{position:relative;width:100%;aspect-ratio:800/480;overflow:hidden;border-radius:12px;border:5px solid #111}}
.frame .screen{{position:absolute;left:0;top:0;transform-origin:0 0}}
.mockbg{{position:absolute;inset:0;background:linear-gradient(180deg,#f2b27a 0%,#d98b5f 45%,#5b6f4a 70%,#33452f 100%)}}
.mockclock{{position:absolute;font-size:104px;font-weight:300;line-height:.9;letter-spacing:-2px}}
.mockclock small{{font-size:24px;letter-spacing:0;margin-left:8px}}
.mockclock div{{font-size:21px;letter-spacing:0;margin-top:8px}}
.mockcard{{position:absolute;width:321px;display:flex;flex-direction:column;gap:6px}}
.mockcard i{{display:block;height:9px;width:70%;border-radius:4px;background:rgba(255,255,255,.18)}}
.mocknext{{position:absolute;padding:14px 16px;font-size:18px;font-weight:700}}
.cardlayer{{position:absolute;inset:0}}
</style></head><body><div class="walls">{figures}</div><script>{kit}</script><script>
const CARDS = {data};
const draw = (first) => document.querySelectorAll("[data-option]").forEach((holder) => {{
  const card = CARDS[Number(holder.dataset.option)];
  if (first || cardMoves(card)) {{
    drawCard(holder, cardHtml(card, {{timers: []}}), card);
  }}
}});
const fit = () => document.querySelectorAll(".frame").forEach((frame) => {{
  frame.querySelector(".screen").style.transform = `scale(${{frame.clientWidth / 800}})`;
}});
addEventListener("resize", fit);
fit();
draw(true);
setInterval(() => draw(false), 1000);
</script></body></html>"""

# A plan's card from Datebook's Show on wall: violet, counting down to it, with when, where and its flight's status,
# fed by the plan in Datebook (its words as given meanwhile, so it shows even before the phone's next snapshot);
# shown on the wall; returns it as the wall shows it
def plan_card(title, start, place, now=None):
    now = now or datetime.datetime.now()
    begins = datebook.read_moment(start)

    # Only a plan with a time
    if not title.strip() or not begins:
        raise ValueError("a plan's card needs its title and start")
    card = make_card({"name": title.strip()[:40], "kind": "plan", "source": {"type": "plan", "plan": title},
                      "pieces": [{"type": "countdown", "to": "{start}", "label": "{when}"},
                                 {"type": "line", "text": "{place}"}, {"type": "line", "text": "{status}"}]}, now=now)
    given = {"title": title, "start": begins.isoformat(timespec="minutes"), "place": place, "status": "",
             "when": f"{begins.strftime('%a')} {begins.hour % 12 or 12}:{begins.minute:02d} "
                     f"{'AM' if begins.hour < 12 else 'PM'}"}

    # The plan's words go in at once, until Datebook's own copy takes over
    with lock:
        store = read_store()
        saved = find_card(store, card["id"])
        saved["values"] = dict(given, **(saved.get("values") or {}))
        write_store(store)
    return show_card(card["id"], now=now)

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

# A plan's values, or "empty" (with the words asked for as its title) when Datebook has no such plan coming
def plan_or_empty(source, now):
    # No such plan is "empty", for a card's when_empty pieces
    try:
        return plan_values(source, now)
    except ValueError:
        return {"empty": True, "title": str(source.get("plan") or ""), "start": "", "when": "", "place": "",
                "status": ""}

# Read a URL's JSON (None on any failure)
def fetch_json(url):
    # Any network problem means nothing
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Nestor"}), timeout=15) as reply:
            return json.loads(reply.read().decode())
    except (OSError, ValueError) as error:
        log.warning("Card look-up failed: %s", error)
        return None

# The scoreboard's address for a league (all of Division I for college basketball, all of FBS for college football,
# not just the featured games)
def scoreboard_url(league):
    groups = SCOREBOARD_GROUPS.get(league)
    return SCOREBOARD_URL.format(SCOREBOARDS[league]) + (f"?groups={groups}&limit=400" if groups else "")

# One team's side of a game as a row: its name, record, score and logo (bold is set by who leads)
def team_row(side):
    team = side.get("team") or {}
    score = side.get("score")
    score = score.get("displayValue", "") if isinstance(score, dict) else str(score or "")
    record = ((side.get("records") or [{}])[0] or {}).get("summary", "")
    logo = team.get("logo") or ((team.get("logos") or [{}])[0] or {}).get("href", "")
    return {"text": team.get("shortDisplayName", ""), "sub": record, "value": score, "icon": logo, "bold": False}

# Make the leading team's row bold (when both scores are numbers and differ)
def mark_leader(rows):
    scores = [row["value"] for row in rows]

    # Only real scores that differ
    if all(score.isdigit() for score in scores) and scores[0] != scores[1]:
        rows[0 if int(scores[0]) > int(scores[1]) else 1]["bold"] = True

# ESPN's id for a team named in words ("Rutgers", "Knicks"), kept once found; "" when there's no such team
def find_team(league, team):
    # Found before
    if (league, team) in team_ids:
        return team_ids[(league, team)]
    listing = fetch_json(TEAMS_URL.format(SCOREBOARDS[league]))
    teams = [entry.get("team") or {} for sport in (listing or {}).get("sports") or [] for group in
             sport.get("leagues") or [] for entry in group.get("teams") or []]
    found = next((entry for entry in teams if team in f"{entry.get('displayName', '')} "
                                                      f"{entry.get('abbreviation', '')}".lower()), None)

    # A listing that didn't come isn't remembered as "no such team"
    if listing is not None:
        team_ids[(league, team)] = str(found["id"]) if found else ""
    return str(found["id"]) if found else ""

# A team's next and last games from its free public schedule: "next" ("vs Michigan · Tue Dec 9 · 6:30 PM"),
# next_opponent, next_when, next_where (home or away) and "last" ("Lost 61–77 at Indiana"); empty when not found
def team_games(league, team, now):
    found = {"next": "", "next_opponent": "", "next_when": "", "next_where": "", "last": ""}
    team_id = find_team(league, team)
    schedule = fetch_json(SCHEDULE_URL.format(SCOREBOARDS[league], team_id)) if team_id else None
    games = []

    # Each game on the schedule: when, whether it's to come or over, and both sides
    for event in (schedule or {}).get("events") or []:
        competition = (event.get("competitions") or [{}])[0]
        sides = competition.get("competitors") or []
        ours = next((side for side in sides if str((side.get("team") or {}).get("id")) == team_id), None)
        theirs = next((side for side in sides if side is not ours), None)

        # Only games with both teams and a time
        if not ours or not theirs or not event.get("date"):
            continue
        when = datetime.datetime.fromisoformat(event["date"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        games.append((when, ((competition.get("status") or {}).get("type") or {}).get("state"), ours, theirs))
    coming = [game for game in games if game[1] == "pre" and game[0] > now]
    played = [game for game in games if game[1] == "post"]

    # The next game: who, when, where
    if coming:
        when, _, ours, theirs = min(coming, key=lambda game: game[0])
        name = (theirs.get("team") or {}).get("shortDisplayName", "")
        home = ours.get("homeAway") == "home"
        clock = f"{when.strftime('%a %b')} {when.day} · {when.hour % 12 or 12}:{when.minute:02d} " \
                f"{'AM' if when.hour < 12 else 'PM'}"
        found.update(next=f"{'vs' if home else 'at'} {name} · {clock}", next_opponent=name, next_when=clock,
                     next_where="home" if home else "away")

    # The last game played: won or lost, the score, where
    if played:
        when, _, ours, theirs = max(played, key=lambda game: game[0])
        name = (theirs.get("team") or {}).get("shortDisplayName", "")
        home = ours.get("homeAway") == "home"
        found["last"] = f"{'Won' if ours.get('winner') else 'Lost'} {team_row(ours)['value']}–" \
                        f"{team_row(theirs)['value']} {'vs' if home else 'at'} {name}"
    return found

# A game from a free public scoreboard: the two teams (left away, right home) with their scores, records and logos,
# "teams" as rows (the leader bold), its status ("8:14 - 2nd Half", "Final"), whether it's live or over; with no game
# on today's board, "empty" with the team's next and last games instead
def scores_values(source, now=None):
    now = now or datetime.datetime.now()
    league = str(source.get("league") or "").lower()
    team = str(source.get("team") or "").lower()

    # Only leagues the scoreboard has
    if league not in SCOREBOARDS or not team:
        raise ValueError(f"scores need a league ({', '.join(SCOREBOARDS)}) and a team")
    board = fetch_json(scoreboard_url(league))

    # A scoreboard that didn't answer is a failure, not "no game"
    if board is None:
        raise ValueError("the scoreboard didn't answer")

    # The team's game on the board
    for event in board.get("events") or []:
        sides = ((event.get("competitions") or [{}])[0]).get("competitors") or []
        names = " ".join(f"{side['team'].get('displayName', '')} {side['team'].get('abbreviation', '')}".lower()
                         for side in sides if side.get("team"))

        # Only the team's game
        if team not in names or len(sides) != 2:
            continue
        away = next((side for side in sides if side.get("homeAway") == "away"), sides[0])
        home = next((side for side in sides if side.get("homeAway") == "home"), sides[1])
        rows = [team_row(away), team_row(home)]
        state = ((event.get("status") or {}).get("type") or {})
        mark_leader(rows)
        return {"left": rows[0]["text"], "right": rows[1]["text"], "left_score": rows[0]["value"],
                "right_score": rows[1]["value"], "left_record": rows[0]["sub"], "right_record": rows[1]["sub"],
                "left_logo": rows[0]["icon"], "right_logo": rows[1]["icon"], "teams": rows,
                "status": state.get("shortDetail", ""), "live": state.get("state") == "in",
                "ended": state.get("state") == "post", "empty": False}
    return dict(team_games(league, team, now), empty=True, status="No game today", live=False, ended=False, teams=[])

# A bus's time as a card writes it: "2:16 PM"
def bus_clock(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

# The next Rutgers buses at a stop, live from Rutgers' own feed (free): the stop's name, "to" (the stop they're wanted
# toward, "" for none), "buses" (lines like "LX · 2:16 PM · 2 min late", for a list piece), "bus_rows" (route, time and
# state as rows, late ones warned), route1, due1, late1, away1 (minutes until it leaves) and arrive1 (when it gets to
# "to"; "" without one) ... for each of the next few, "soon" (one is due within 10 minutes) and "empty" when none are
# coming
def bus_values(source):
    found = campus_buses.next_buses(str(source.get("stop") or ""), str(source.get("route") or ""),
                                    str(source.get("to") or ""), count=int(source.get("count") or BUS_COUNT))
    values = {"stop": found["stop"], "to": found["to"], "buses": [], "bus_rows": [], "soon": False,
              "empty": not found["buses"]}

    # Each bus coming, as a line, a row and numbered fields
    for number, bus in enumerate(found["buses"], 1):
        due = bus["expected"]
        clock = bus_clock(due)
        away = max(0, round((due - datetime.datetime.now(due.tzinfo)).total_seconds() / 60))
        late = bus["minutes_late"]
        state = ("on time" if late == 0 else f"{late} min late" if late > 0 else f"{-late} min early") if bus["live"] \
            else "scheduled"
        values["buses"].append(f"{bus['route']} · {clock} · {state}")
        values["bus_rows"].append({"text": bus["route"], "sub": clock, "value": state,
                                   "warn": bool(bus["live"] and late > 0)})
        values["soon"] = values["soon"] or due - datetime.datetime.now(due.tzinfo) <= datetime.timedelta(minutes=10)
        values.update({f"route{number}": bus["route"], f"due{number}": clock, f"late{number}": state,
                       f"away{number}": away, f"arrive{number}": bus_clock(bus["arrives"]) if bus["arrives"] else ""})

    # A stop with nothing coming says so
    if not values["buses"]:
        values["buses"] = ["No buses in the next 3 hours"]
    return values

# A value inside JSON by its path (keys and list positions joined by dots, like "data.0.price"); None when it isn't
# there
def json_path(data, path):
    # Step by step down the path
    for step in [step for step in str(path or "").split(".") if step]:
        # Lists take positions, objects take keys
        if isinstance(data, list) and step.lstrip("-").isdigit() and -len(data) <= int(step) < len(data):
            data = data[int(step)]
        elif isinstance(data, dict) and step in data:
            data = data[step]
        else:
            return None
    return data

# A feed's value for a card: yes/no stays yes/no (for show_when and alert); numbers get "decimals" (whole numbers
# stay whole, others 2 unless it says) and "commas" when asked; then "before" and "after" ($, %)
def feed_text(value, how):
    how = how if isinstance(how, dict) else {}

    # A number sent as text counts as a number when it's to be rounded or get commas
    if isinstance(value, str) and ("decimals" in how or how.get("commas")) and re.fullmatch(r"-?\d+(\.\d+)?", value):
        value = float(value)

    # Nothing, yes/no, numbers, then anything else as text
    if value is None:
        return ""
    elif isinstance(value, bool):
        return value
    elif isinstance(value, (int, float)):
        decimals = int(how.get("decimals", 0 if isinstance(value, int) else 2))
        text = f"{value:,.{decimals}f}" if how.get("commas") else f"{value:.{decimals}f}"
    elif isinstance(value, (dict, list)):
        text = json.dumps(value)[:80]
    else:
        text = str(value)[:200]
    return f"{how.get('before', '')}{text}{how.get('after', '')}"

# A free public JSON feed's values (any address on the public internet, nothing at home): each of "fields" ({"price":
# "data.0.price"}, or {"price": {"path": "data.0.price", "decimals": 0, "commas": true, "before": "$"}}) and each of
# "lists" as rows ({"rows": {"path": "items", "text": "name", "value": "price", "sub": "...", "icon": "logo", "max": 6,
# "format": {"value": {"before": "$"}}}}; a key's path "" is the item itself); "empty" when none found anything
def feed_values(source):
    data = fetch_public(str(source["url"]), FEED_BYTES)
    values = {}

    # Not too big
    if len(data) > FEED_BYTES:
        raise ValueError("the feed sent more than 512 KB")

    # Only JSON
    try:
        data = json.loads(data.decode("utf-8", "replace"))
    except ValueError:
        raise ValueError("the feed didn't send JSON")

    # Each field by its path
    for name, how in (source.get("fields") or {}).items():
        values[name] = feed_text(json_path(data, how.get("path") if isinstance(how, dict) else how), how)

    # Each list, as rows
    for name, how in (source.get("lists") or {}).items():
        how = how if isinstance(how, dict) else {"path": how}
        items = json_path(data, how.get("path"))
        items = items[:int(how.get("max") or 12)] if isinstance(items, list) else []
        values[name] = [{key: feed_text(json_path(item, how[key]), (how.get("format") or {}).get(key))
                         for key in ("text", "sub", "value", "icon") if key in how} for item in items]
    values["empty"] = all(value in ("", []) for value in values.values())
    return values

# A card's fresh values from a free source (weather, a Datebook plan, a scoreboard, buses or a feed); None for no
# source and web look-ups (those count toward the day's 100)
def free_values(source, unit, now):
    kind = source.get("type", "none")

    # Each free source its own way
    if kind == "weather":
        return weather_values(source, unit)
    elif kind == "plan":
        return plan_or_empty(source, now)
    elif kind == "scores":
        return scores_values(source, now)
    elif kind == "buses":
        return bus_values(source)
    elif kind == "feed":
        return feed_values(source)
    return None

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

# Download the pictures a card's icons will use from its new values (team logos and such), a few at a time; a bad one
# is only logged (the row shows without it)
def fetch_icons(card, values):
    wanted = []

    # Each piece's own icon, and each of its rows' (given, or from the source)
    for piece in card["pieces"] + (card.get("when_empty") or []):
        given = values.get(piece["from"]) if piece.get("from") else piece.get("rows")
        rows = [row for row in given if isinstance(row, dict)] if isinstance(given, list) else []
        wanted += [filled(str(owner.get("icon") or ""), values) for owner in [piece] + rows]
    new = [url for url in dict.fromkeys(wanted) if url.startswith(("http://", "https://")) and not saved_picture(url)]

    # Each new picture, up to a handful
    for url in new[:ICONS_AT_ONCE]:
        # A picture that can't be used is skipped
        try:
            fetch_picture(url)
        except ValueError as error:
            log.info("Card icon %s skipped: %s", url, error)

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

    # Free sources at once, web look-ups within today's cap; any failure keeps the last values
    try:
        values = free_values(source, unit, now)

        # A plan not in Datebook's copy yet keeps the words it came with (Show on wall); a web look-up only within
        # today's cap, with a key, while it isn't over
        if source["type"] == "plan" and values.get("empty") and card.get("values"):
            values = dict(card["values"], empty=True)
        elif source["type"] == "web":
            store = read_store()
            client = claude()

            # Within the cap, with a key, while it isn't over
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

    # Logos and other icons named in the new values are downloaded, so the wall can show them
    if values:
        fetch_icons(card, values)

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
        kept = [card for card in store["cards"] if card.get("favourite") or card.get("moved") or card.get(
            "opened", "") >= oldest]  # moved ones wait for Aden to say they can go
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

    # Each card's schedules (not the old ones moved to the card types)
    for card in read_store()["cards"]:
        # Moved cards never pop up
        if card.get("moved"):
            continue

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
# once) and the ones watching a field (show_when), popping those up when it turns yes; pops scheduled ones with a soft
# chime (never in quiet hours or the sleeping period; a plan's card waits for the morning while the plan is still to
# come), and clears unused cards once a day
class CardScheduler:
    # Start the background loop
    def __init__(self, announcer, settings):
        self.announcer = announcer
        self.unit = settings.get("temperature_unit", "fahrenheit")
        self.waiting = []  # plan cards held over the night: names
        self.cleared = None
        self.stopped = False  # Set to end this loop, when a new one takes over (a restart)
        threading.Thread(target=self.run, name="wall-cards", daemon=True).start()

    # The soft chime on the speaker
    def chime(self):
        from nestor.sounds import play_sound  # Imported here only: sounds load the chime maker

        # A chime that can't play is only logged
        try:
            play_sound(self.announcer, "card")
        except Exception as error:
            log.info("Card chime didn't play: %s", error)

    # A card watching a yes/no field (show_when), just refreshed: when the field turns yes the card pops up by itself
    # with a soft chime (never at night), and when it turns no the card closes 10 minutes later
    def watch(self, card, now, quiet):
        before = is_yes((card.get("values") or {}).get(card["show_when"]))
        fresh = find_card(read_store(), card["id"]) or {}
        after = is_yes((fresh.get("values") or {}).get(card["show_when"]))

        # Turned yes: up it goes; turned no: it closes a while later
        if after and not before and not quiet:
            show_card(card["id"], self.chime, now)
        elif before and not after:
            # One change to the store at a time
            with lock:
                store = read_store()
                saved = find_card(store, card["id"])

                # The card may have been deleted meanwhile
                if saved:
                    saved["hide_at"] = (now + datetime.timedelta(minutes=SHOW_WHEN_MINUTES)).isoformat(
                        timespec="seconds")
                    write_store(store)

    # Refresh, pop and clear, every 30 seconds
    def run(self):
        # Runs as long as Nestor does
        while not self.stopped:
            # A failing round is logged and the loop goes on
            try:
                self.round(datetime.datetime.now())
                health.worked("cards")
            except Exception as error:
                log.warning("Card round failed: %s", error)
                health.failed("cards", error)
            time.sleep(LOOP_SECONDS)

    # One round: refresh what's up, pop what's due, and clear unused cards once a day
    def round(self, now):
        up = wall_live.screen.get("card_ids") or []
        live_web = 0
        quiet = self.announcer.quiet_hours.is_quiet(now)

        # Each card up on the wall (or watching for its moment) that's due a refresh
        for card in read_store()["cards"]:
            last = card.get("refreshed")
            due = not last or now - datetime.datetime.fromisoformat(last) >= datetime.timedelta(
                minutes=card.get("every") or 0)

            # Only cards on the wall or watching a field, with a source, when due (never moved ones); web ones at
            # most 3 at once
            if card.get("moved") or (card["id"] not in up and not card.get("show_when")) or not card.get("every") or \
                    not due:
                continue
            elif card["source"].get("type") == "web":
                live_web += 1

                # Past three, the rest wait
                if live_web > LIVE_AT_ONCE:
                    continue
            refresh_card(card["id"], self.unit, now)

            # A card watching a field may pop up or start closing
            if card.get("show_when"):
                self.watch(card, now, quiet)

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

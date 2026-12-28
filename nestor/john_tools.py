# Hey John's tools: what Claude can look up and do through Nestor (Datebook, reminders, timers and alarms, trains, the
# day ahead and goodnight, volume, recent alerts, lights, Spotify, memory) plus web search, with the context line John
# sees before each thing the user says
import datetime
import json
import logging
import anthropic
from nestor import repair
from nestor import datebook
from nestor import campus_buses
from nestor import card_types
from nestor import govee
from nestor import john_rules
from nestor import journeys
from nestor import memory
from nestor import mic_mute
from nestor import phone_finder
from nestor import radio_voice
from nestor import reminders
from nestor import routines
from nestor import spotify
from nestor import strip_animation
from nestor import study
from nestor import timers
from nestor import trains
from nestor import trip_watch
from nestor import wall_cards
from nestor import wall_live
from nestor.announcer import read_history
from nestor.briefing import build_briefing
from nestor.config import load_secrets
from nestor.spoken import spoken_clock
from nestor.spoken import spoken_moment
TRIP_FILLER = ("my", "the", "trip", "next", "to", "show", "me")  # words that don't name a trip
MAX_TOOL_RESULT = 12000  # Characters; a tool result longer than this is cut, so one answer stays affordable
SPEAK_WAIT_SECONDS = 45  # The speak tool waits this long to report whether it was really said (the connector waits 60)
TEXT = {"type": "string"}
CARD_ACTIONS = ("show", "close", "save_pick", "rename_pick", "delete_pick", "list", "read")
WALL_ACTIONS = ("open", "close", "flip_trains", "trains_from", "list", "week", "train_stops", "scroll", "off", "wake",
                "dim", "bright", "hide", "unhide", "keep_on", "undo", "whats_on")
WALL_SCREENS = {"week": "week", "weather": "weather", "fencing": "fencing", "men's foil": "fencing", "foil": "fencing",
                "trip": "trip", "lists": "lists", "trains": "trains", "playing": "playing", "music": "playing",
                "office": "office", "john's office": "office", "gaming": "gaming", "gaming screen": "gaming",
                "loft": "gaming", "gaming loft": "gaming"}
RAIL_NAMES = {"later today": "later", "later": "later", "trains": "trains", "men's foil": "foil", "foil": "foil",
              "fencing": "foil", "music": "music", "now playing": "music"}
# What a rule for John is made of: its category, words and when it applies (empty fields: any time)
RULE_FIELDS = {"category": {"type": "string", "enum": list(john_rules.CATEGORIES)},
               "text": {"type": "string", "description": "The rule in plain words, like 'Never call me chief'"},
               "from": {"type": "string", "description": "HH:MM it starts applying each day (24-hour); empty for "
                                                         "all day"},
               "to": {"type": "string", "description": "HH:MM it stops applying; empty for all day"},
               "nestor_time": {"type": "string", "enum": [""] + list(john_rules.NESTOR_TIMES)},
               "days": {"type": "string", "description": "Days it applies: 'weekends', 'weekdays', or like "
                                                         "'mon wed fri'; empty for every day"}}
WHICH_LIGHTS = {"type": "string", "description": "Which lights, in the user's words: 'the lights', 'the wall', 'both "
                "lights', or a group name; empty if they didn't say"}
ANIMATION = {"type": "string", "description": (
    "A segment animation for the wall strip (15 segments, 1 at the bottom left, running round clockwise), as JSON "
    "text; \"\" for none. Bulbs ignore it and play the effect. One piece {\"pattern\": ...} or {\"layers\": [1 to 4 "
    "pieces, later ones on top]}. Pieces and their settings: band (width 0-1, softness 0-1, motion "
    "forward/back/bounce), gradient (motion forward/back/none, repeat 1-8), blocks (size 1-15, motion "
    "forward/back/swap/none), fill (motion fill/empty/fill-empty, from, spread forward/back/both), sparkle (density "
    "0-1), comet (tail 0-1, motion forward/back), ripple (from), wave (waves 1-8, motion forward/back), frames "
    "(frames: [{\"colors\": ..., \"seconds\": 0.5}], fade true/false, loop true/false). Any piece may add colors (1 "
    "to 4; the mood's by default), background (a colour, or none to show the layer below) and cycle (seconds per "
    "loop at medium speed; the mood's speed still scales it). Colours: names, #rrggbb, dark (off), or c1 to c4 for "
    "the mood's own colours. A frame's colors: a list stretched over the strip, or ranges like {\"1-5\": \"red\", "
    "\"6-15\": \"c2\"} (others dark). from: a segment number, start, end, or a place: bottom left, left side, top "
    "left, top, top right, right side, bottom right, bottom. Example: {\"pattern\": \"band\", \"width\": 0.25, "
    "\"motion\": \"bounce\"}")}
WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 8}
log = logging.getLogger(__name__)

# A tool definition for Claude: every listed property is required, and tools with several inputs get a strict schema
# unless strict says otherwise (Claude allows at most 20 strict tools, their schemas together must stay small enough,
# and a tool with one input or none has little to check)
def tool(name, description, properties=None, strict=None):
    properties = properties or {}
    strict = len(properties) > 1 if strict is None else strict
    return {"name": name, "description": description, "strict": strict,
            "input_schema": {"type": "object", "properties": properties, "required": list(properties),
                             "additionalProperties": False}}

# Every tool John can use through Nestor
def tool_definitions():
    return [
        tool("datebook_overview", "Read the user's Datebook: their calendar events from today to 14 days ahead (with "
             "places, leave-by times and what to bring), plans waiting to be added to the calendar, bills, "
             "assignments, packages, trips, notes, their Datebook reminders and train trip. Also says whether their "
             "phone is home and whether the copy is old."),
        tool("datebook_action", "Do something in Datebook. done crosses a bill, assignment, package, reminder or "
             "to-do off at once (struck through on the wall today, gone tomorrow), undone brings one back, todo adds "
             "a to-do to the user's to-do list (text, with day when one is said): all three take effect straight "
             "away, and the phone catches up when it's home. new_plan sends words to Datebook (a plan, a reminder "
             "or a note, e.g. 'dinner with Sam Friday at 7'), which shows its usual prompt on the phone to confirm; "
             "add shows the Add to calendar prompt for a waiting plan; ignore ignores a waiting plan. Use ids from "
             "datebook_overview.",
             {"action": {"type": "string", "enum": ["new_plan", "add", "ignore", "done", "undone", "todo"]},
              "id": {"type": "string", "description": "The item's id for add, ignore, done and undone; empty "
                                                       "otherwise"},
              "text": {"type": "string", "description": "The plan's words for new_plan, the to-do for todo; empty "
                                                         "otherwise"},
              "day": {"type": "string", "description": "For todo: its day, YYYY-MM-DD, when one is said; empty "
                                                        "otherwise"}}),
        tool("find_my_phone", "Ring the user's phone so they can find it ('where is my phone', 'ring my "
             "phone', 'I lost my phone'). It rings for up to 2 minutes at full volume, even on silent, and "
             "vibrates; pressing a volume button on it stops it."),
        tool("add_reminder", "Add a Nestor reminder, spoken at home on the speaker 15 minutes ahead and at its time.",
             {"text": {"type": "string", "description": "What to remind about, e.g. 'take the pizza out'"},
              "at": {"type": "string", "description": "Local date and time, like 2026-11-18T09:30"}}),
        tool("list_reminders", "List Nestor's reminders: one-off ones with their ids, repeating ones, and today's."),
        tool("delete_reminder", "Delete a one-off Nestor reminder by its id (from list_reminders).", {"id": TEXT}),
        tool("start_my_day", "The user said 'start my day' (or good morning, I'm up): ends the sleeping period "
             "and reads the day ahead and anything held overnight aloud. It speaks for itself, so add nothing after "
             "it."),
        tool("goodnight", "The user said 'goodnight' (or going to bed): reads tomorrow's preview aloud, then "
             "starts the sleeping period until morning. It speaks for itself, so add nothing after it."),
        tool("briefing", "Get the briefing as text, to answer questions about the weather, the day or tomorrow. "
             "When the weather couldn't be loaded, or is an old forecast, it says so, with the reason at the end.",
             {"day": {"type": "string", "enum": ["today", "tomorrow"]}}),
        tool("set_volume", "Set the speaker's volume (music, John and everything else).",
             {"percent": {"type": "integer", "description": "0 to 100"}}),
        tool("recent_alerts", "The latest alerts Nestor announced or held (Datebook, reminders, GitHub...), newest "
             "first.",
             {"count": {"type": "integer", "description": "How many, 1 to 10"}}),
        tool("set_timer", "Start a timer that rings on the speaker when it's done (it shows on the wall's Timer "
             "card). With no length said, use the cards tool (show, type timer) instead: it asks.",
             {"minutes": {"type": "number", "description": "How long, e.g. 10 or 0.5"},
              "label": {"type": "string", "description": "What it's for, e.g. 'pasta'; empty if not said"}}),
        tool("set_alarm", "Set an alarm that rings on the speaker until stopped (it shows on the wall's Alarm card). "
             "One-off (the next time that time comes round, or on a date) or repeating on days. With no time said, "
             "use the cards tool (show, type alarm) instead: it asks.",
             {"time": {"type": "string", "description": "24-hour time, like 07:00"},
              "date": {"type": "string", "description": "A date like 2026-11-20 for a one-off on that day; empty "
                       "for the next time that time comes round, or for a repeating alarm"},
              "days": {"type": "string", "description": "For a repeating alarm: daily, weekdays, weekends, or days "
                       "like 'mon, wed, fri'; empty for a one-off"},
              "label": {"type": "string", "description": "What it's for, e.g. 'gym'; empty if not said"}}),
        tool("list_timers", "List the timers and alarms set, with their ids, when they ring and what's left."),
        tool("cancel_timer", "Cancel a timer or alarm by its id (from list_timers).", {"id": TEXT}),
        tool("stop_ringing", "Stop the timer or alarm that's ringing now."),
        tool("snooze", "Snooze the timer or alarm that's ringing now.",
             {"minutes": {"type": "integer", "description": "How long, if said (e.g. 'snooze for 2 minutes'); "
                          "otherwise 9"}}),
        tool("start_study_session", "Start a study session of focus and break blocks that ring on the speaker at "
             "each switch, with a full-screen Study timer card on the wall ('start a study session', 'study timer', "
             "'study with me', and 'pull up the study timer' when none is on). Pass only what the user said, empty "
             "for the rest: if something is missing it answers with ask, the one short question to put to them "
             "word for word; then call again with everything heard so far. If a session is on it asks whether to "
             "replace it; on yes call again with replace true. Once started, say its note (when there is one), "
             "then its read_back word for word, and nothing more.",
             {"focus": {"type": "string", "description": "Focus minutes, like '45'; 'usual' for 'the usual'; empty "
                                                         "if not said"},
              "break": {"type": "string", "description": "Break minutes, like '15'; 'usual' for 'the usual'; empty "
                                                         "if not said"},
              "start": {"type": "string", "description": "'now', or a 24-hour time like 15:00 (the sensible half "
                                                         "of the day); empty if not said"},
              "end": {"type": "string", "description": "A 24-hour time like 21:00 ('until 9' at 3 PM is 21:00); "
                                                       "empty if not said"},
              "replace": {"type": "boolean", "description": "True only after the user said yes to replacing the "
                                                            "session that's on"}},
             strict=False),  # not strict: keeps John's tool grammar small; Nestor checks the inputs itself
        tool("study_session_status", "How the study session is going ('how long is left'): answer with its said "
             "line."),
        tool("change_study_session", "Change the study session that's on: a new end ('change the end to 8'), "
             "and/or show its Study timer card on the wall again ('pull up the study timer') or close it. Say its "
             "note when there is one.",
             {"end": {"type": "string", "description": "A 24-hour time like 20:00; empty to keep it"},
              "card": {"type": "string", "enum": ["", "show", "close"]}},
             strict=False),  # not strict, like start_study_session
        tool("end_study_session", "End the study session now ('end the session', 'I'm done studying'). Its "
             "switches stop; other timers and alarms carry on."),
        tool("next_trains", "The next NJ Transit trains for a trip, live: departure times, tracks and delays. Leave "
             "both stations empty for the user's saved trip, and set reverse for the way back.",
             {"from_station": {"type": "string", "description": "Station name or code, or empty"},
              "to_station": {"type": "string", "description": "Station name or code, or empty"},
              "reverse": {"type": "boolean", "description": "True for the saved trip's way back"}}),
        tool("next_buses", "The next Rutgers campus buses leaving a stop (New Brunswick), with live delays when the "
             "bus is running: route, where it's headed, when it's due, how late, and when it gets to to_stop (when "
             "one is given). Say the next two in one "
             "sentence, like 'The LX leaves College Ave at 2:16, two minutes late, then another at 2:22'.",
             {"from_stop": {"type": "string", "description": "The stop in the user's words, like 'College Ave' or "
                                                             "'Busch Student Center'"},
              "route": {"type": "string", "description": "The route, like LX, A, EE or H; empty for any"},
              "to_stop": {"type": "string", "description": "Where they're going, to only count buses that stop "
                                                           "there; empty if not said"}}),
        tool("set_lights", "Control the Govee lights directly: on or off, a colour, white at a colour temperature, "
             "and/or a brightness. Those lights leave any mood; other lights carry on with theirs.",
             {"lights": WHICH_LIGHTS,
              "power": {"type": "string", "enum": ["on", "off", "keep"]},
              "color": {"type": "string", "description": "A colour name (red, amber, purple...) or #rrggbb; empty "
                        "for none"},
              "white_kelvin": {"type": "integer", "description": "White light from 2000 (warm) to 6500 (daylight); "
                               "0 for none"},
              "brightness": {"type": "integer", "description": "1 to 100; 0 to keep it as it is"}}),
        tool("preview_mood", "Show a lighting mood on some lights now: one look with a fun name you made up. Use it "
             "in the mood conversation, one look at a time. Each group of lights can show its own mood.",
             {"lights": WHICH_LIGHTS,
              "name": {"type": "string", "description": "A fun name, e.g. 'Popcorn Sunset'"},
              "colors": {"type": "array", "items": {"type": "string"}, "description": "1 to 4 colours (names or "
                         "#rrggbb)"},
              "effect": {"type": "string", "enum": list(govee.EFFECTS)},
              "speed": {"type": "string", "enum": list(govee.SPEEDS)},
              "brightness": {"type": "integer", "description": "1 to 100"},
              "animation": ANIMATION},
             strict=False),  # not strict: with the animation field, the two mood tools made John's tool grammar too big
        tool("adjust_mood", "Tweak the mood showing now (\"warmer\", \"slower\", \"more purple\", \"dimmer\") "
             "instead of making a new one. Only what changes is set.",
             {"lights": WHICH_LIGHTS,
              "colors": {"type": "array", "items": {"type": "string"}, "description": "New colours; empty to keep"},
              "effect": {"type": "string", "enum": ["keep"] + list(govee.EFFECTS)},
              "speed": {"type": "string", "enum": ["keep"] + list(govee.SPEEDS)},
              "brightness": {"type": "integer", "description": "1 to 100; 0 to keep"},
              "name": {"type": "string", "description": "A new fun name if it changed a lot; empty to keep"},
              "animation": {"type": "string", "description": "A new strip animation as JSON (written as in "
                            "preview_mood); \"\" to keep it; \"none\" to take it away"}},
             strict=False),  # not strict, like preview_mood: Nestor fills in and checks its inputs itself
        tool("save_mood", "Save the mood showing now under a name, to use again later.",
             {"name": TEXT, "lights": WHICH_LIGHTS}),
        tool("list_moods", "List the saved moods with their colours and effects."),
        tool("lights_status", "What the lights are showing now: the moods playing and their groups, and each "
             "light's group, mood, power, brightness and colour."),
        tool("use_mood", "Show a saved mood by its name. A mood that asks for colours needs them each time: if it "
             "says so, ask the user which colours they want (1 to 4, names or hex), then call again with them.",
             {"name": TEXT, "lights": WHICH_LIGHTS,
              "colors": {"type": "array", "items": {"type": "string"},
                         "description": "For a mood that asks for colours: the 1 to 4 chosen; empty otherwise"}}),
        tool("mood_asks_colors", "Turn on or off whether a saved mood asks for its colours every time it's used (it "
             "keeps its effect, speed and brightness), e.g. \"make Movie Time ask for colours\".",
             {"name": TEXT, "ask": {"type": "boolean"}}),
        tool("delete_mood", "Delete a saved mood by its name.", {"name": TEXT}),
        tool("rename_mood", "Give a saved mood a new name (it keeps its look).",
             {"name": {"type": "string", "description": "The mood's name now"},
              "new_name": {"type": "string", "description": "Its new name"}},
             strict=False),  # not strict: keeps John's tool grammar small; Nestor checks the names itself
        tool("play_music", "Play music on Spotify on the user's phone or laptop (not the speaker): a song, artist, "
             "album or one of their playlists by name. With an empty query it resumes, or moves the music to the "
             "named device.",
             {"query": {"type": "string", "description": "What to play, e.g. 'Taylor Swift' or 'Gym'; empty to resume"},
              "kind": {"type": "string", "enum": list(spotify.KINDS), "description": "any if unsure"},
              "device": {"type": "string", "description": "e.g. 'laptop' or 'phone'; empty for where it's playing or "
                                                          "was last played"}}),
        tool("music_control", "Pause, resume, skip to the next or previous song on Spotify, or check what's playing.",
             {"action": {"type": "string", "enum": ["pause", "resume", "next", "previous", "now_playing"]}}),
        tool("show_on_wall", "Open a bigger screen on the wall display (the 7-inch screen at home): the user's week "
             "(today in full and the next 6 days), the weather (the next 12 hours in words), men's foil this week, "
             "the trip to their next plan (leave time, walk, train, station, flight), their lists (bills, "
             "assignments, trips and packages), the trains both ways, what's playing, or your own office (a noir "
             "scene of you at your desk that shows what Claude Code is doing on the PC), or the gaming screen (your "
             "loft in the glass city, for when the user games: it never changes the lights); close closes it. It "
             "closes by itself after 30 seconds, except the office and the gaming screen, which stay until they're "
             "closed (the gaming screen also at the wall's dark-screen time). Use it when asked to show something on "
             "the wall or screen, and for 'open the gaming screen' or 'I'm done gaming' (close).",
             {"view": {"type": "string", "enum": list(wall_live.WALL_VIEWS)}}),
        tool("show_trip", "Open one of the user's trips on the wall display: its whole-trip card (every day's steps, "
             "the next flight's status, booking codes, when to leave). Use it for 'show my Chicago trip', 'what's my "
             "next trip' or 'show my trip'. Returns the trip's dates, how far off it is, what's next and each day's "
             "steps; say one short line about it, like 'Here's Chicago. You leave at 5:02 tomorrow.'",
             {"which": {"type": "string", "description": "Words of the trip's name, like 'Chicago'; empty for the "
                                                         "next trip"}}),
        tool("wall_control", "Work the wall display like a finger would, and more (anything a tap can do): open a "
             "screen (target: week, weather, fencing, trip, lists, trains, playing, office, gaming), close what's "
             "open, "
             "flip_trains "
             "(the Trains screen to the way back, or back again), trains_from (target: a station; the Trains screen "
             "for it), list (target: bills, assignments, trips, packages, or all), week (target: next or this), "
             "train_stops (target: a train's time like 4:40), scroll (target: up or down), off (the screen goes dark "
             "for minutes, 60 if not said), wake (lights it up again, and shows the wall over the night clock), dim "
             "(for minutes), bright (back to normal), hide (target: later today, trains, men's foil or music; hidden "
             "until midnight), unhide, keep_on (no night clock until minutes from now, or midnight), undo (puts back "
             "your last wall action), whats_on (what's on the wall now). Use it unasked when the wall clearly helps "
             "an answer, e.g. open the Trains screen (flipped for the way back) when asked about trains; it glows "
             "where it changed, so just say one short line about it.",
             {"action": {"type": "string", "enum": list(WALL_ACTIONS)},
              "target": {"type": "string", "description": "What it acts on (see the actions); empty if none"},
              "minutes": {"type": "integer", "description": "For off, dim and keep_on; 0 for the usual"}},
             strict=False),  # not strict: its long list of actions would make Claude's tool grammar too big
        tool("cards", "John's cards on the wall: 13 fixed types, each one card with a plain name. show fills a "
             "card (type, plus answers with whatever OWNER already said, in their words): Nestor works out what's "
             "still missing and answers {ask: a question, choices} (say the ask line word for word and nothing "
             "else; the wall shows the question with tap buttons) or {made, said} (say the said line). Never ask "
             "the card's questions yourself and never name a card: just call show again with the new answer. "
             "Types and answers: timer (length like \"10 minutes\", label if said; a second timer joins the Timer "
             "card), study (focus, break, start, end), alarm (time, label, days), buses (stop, route: a route's "
             "letters or any), trains (none: the usual line both ways), trip (plan: words of a Datebook plan, or "
             "none for the next), weather (place, or none for home), clock (city), countdown (what, date if said), "
             "scores (team, league only if said), list (list: assignments, bills, packages, trips or todos), "
             "package (none: the next delivery), custom (what: anything else; then make it with spec). A quick "
             "pick fills one by its name: answers {pick: its name}. close closes a type's card (a Timer, Alarm or "
             "Study timer only hides; the timers go on). save_pick saves the type's card as a quick pick (name if "
             "OWNER gave one); rename_pick (name, value: new name) and delete_pick (name). list says what's up, "
             "with each card's latest data, and the quick picks; read is the same for one type. Custom spec (the "
             "card as JSON; its name is always Custom): {\"size\", \"slot\", \"pieces\": [...], \"source\": "
             "{...}, \"every_minutes\", \"status\", \"alert\", \"when_empty\"}. "
             "Sizes: small (the Next Trains card's size, about 4 lines), medium (about 8 lines), wide (2 lines, "
             "over the Next card), side (a tall panel over the right side; the default), sheet (the whole "
             "screen). Slots: small goes in trains (on top of Next Trains; the default), top_left (under the "
             "clock), top_right or bottom_right (top or bottom of the right side); medium in trains, top_right or "
             "bottom_right; wide in next. Cards sharing a slot take turns; a tap opens one big. A card too big for "
             "its size is refused with what it needs: drop a piece, fewer rows (\"max\") or a bigger size. "
             "Pieces: big {text, unit, label, icon}, line {text, icon}, list {items, or from: a list field; max}, "
             "rows {rows: [{text, sub, value, icon, warn, bold}], or from: a list of rows; max} (1-2 rows draw "
             "big like a scoreboard, more like a list), score {left, right, left_score, right_score, status}, "
             "bar {percent, text}, clock {zone (IANA, like Asia/Tokyo), label}, countdown {to (ISO time or "
             "{start}), label}, days_until {to, label}, timer {minutes, label} (a real Nestor timer), chart "
             "{field, label} (that value over the week), picture {url}; icon: a picture address (PNG, JPEG, GIF "
             "or WebP up to 1 MB) or a {field} holding one. Any card: status (label-row text, like \"{status}\"), "
             "alert (a yes/no field that makes the status red, like \"live\"), show_when (a yes/no field: the card "
             "pops up by itself while it's yes and closes 10 min after; free sources only), when_empty (pieces "
             "shown when the source has nothing). Text can use {field} slots filled from the source: none (fixed "
             "text); weather {place} (temp, words, high, low, rain, unit, place); plan {plan: words of a Datebook "
             "plan's title} (title, start, when, place, status); scores {league: nba|wnba|ncaab|nfl|ncaaf|mlb|"
             "nhl|mls|epl, team} (left, right, left_score, right_score, left_record, right_record, left_logo, "
             "right_logo, teams (rows), status, live, ended; no game today: empty, next, last); buses {stop, "
             "route, to, count} (the next Rutgers buses: stop, to, buses (lines), bus_rows (rows), route1, due1, "
             "late1, away1 (minutes until it leaves), arrive1 (when it gets to \"to\")..., soon, empty); feed "
             "{url (a free public JSON address), fields: {name: \"path.0.to.value\" "
             "or {path, decimals, commas, before, after}}, lists: {name: {path, text, sub, value, icon, max}}} "
             "(any public JSON, free); web {ask, fields: {name: meaning}} (a small web look-up, for anything "
             "else; up to 100 a day). Pick free sources first. Example, a game on top of Next Trains: {\"name\": "
             "\"Rutgers\", \"kind\": \"live\", \"size\": \"small\", \"slot\": \"trains\", \"source\": {\"type\": "
             "\"scores\", \"league\": \"ncaab\", \"team\": \"Rutgers\"}, \"status\": \"{status}\", \"alert\": "
             "\"live\", \"show_when\": \"live\", \"pieces\": [{\"type\": \"rows\", \"from\": \"teams\"}], "
             "\"when_empty\": [{\"type\": \"line\", \"text\": \"Next: {next}\"}, {\"type\": \"line\", \"text\": "
             "\"{last}\"}]}. "
             "Say one short line when it's up.",
             {"action": {"type": "string", "enum": list(CARD_ACTIONS)},
              "type": {"type": "string", "enum": list(card_types.TYPES), "description": "The card type"},
              "answers": {"type": "object", "description": "What OWNER said for the card, by the names above "
                          "(\"stop\": \"the yard\"); {} when nothing", "additionalProperties": {"type": "string"}},
              "spec": {"type": "string", "description": "For custom: the card as JSON; empty otherwise"},
              "name": {"type": "string", "description": "A quick pick's name for rename_pick and delete_pick, or a "
                       "new pick's name for save_pick; empty otherwise"},
              "value": {"type": "string", "description": "The new name for rename_pick; empty otherwise"}},
             strict=False),  # not strict, like wall_control: Nestor checks its inputs itself
        tool("plan_journey", "Plan how the user would get somewhere, step by step (walks, each train or bus with its "
             "stops and times, transfers, or a drive), and show it on the wall. Use it for 'show me the journey to X', "
             "'how would I get to X by bus', 'help me plan a trip to X using ...', and to re-plan for follow-ups "
             "('what if I leave at 3', 'by train instead'). Answer with its one-line summary, then offer to make it a "
             "plan. Nothing is saved.",
             {"to": {"type": "string", "description": "The place, in the user's words or as an address"},
              "mode": {"type": "string", "enum": ["transit", "bus", "walk", "drive"],
                       "description": "transit uses Rutgers buses when they help; bus always takes a campus bus"},
              "only": {"type": "string", "enum": ["", "train", "bus"],
                       "description": "For transit: trains only or buses only, when asked; empty for both"},
              "leave_at": {"type": "string", "description": "HH:MM or YYYY-MM-DDTHH:MM when leaving; empty for now"},
              "arrive_by": {"type": "string", "description": "HH:MM or YYYY-MM-DDTHH:MM to be there by; empty if not "
                                                             "said"},
              "first_by": {"type": "string", "enum": ["", "drive", "walk"],
                           "description": "For 'drive (or walk) to the station, then the train': how to get to the "
                                          "station; empty otherwise"},
              "station": {"type": "string", "description": "The station for first_by, like 'New Brunswick'; empty "
                                                           "otherwise"},
              "asked": {"type": "string", "description": "What the user asked, in a few words, for the wall"}}),
        tool("make_journey_plan", "Make the last journey from plan_journey a plan when the user says yes ('make it a "
             "plan', 'save it'): it goes straight onto their calendar through Datebook, with its travel mode.",
             {"title": {"type": "string", "description": "What the plan is, like 'Dinner with Sam'; empty: the "
                                                         "place's name"}}),
        tool("remember", "Remember a lasting fact about the user when asked, or what lighting they liked for an "
             "activity (e.g. 'likes dim warm drifting light for comedies').", {"fact": TEXT}),
        tool("forget", "Forget remembered facts containing these words, when asked.", {"about": TEXT}),
    ]

# The tools Claude Code and Claude Desktop get through the connector: John's, without his memory (it stays John's),
# plus speaking on the speaker, the home's status and the repair tools
def connector_tool_definitions():
    tools = [tool for tool in tool_definitions() if tool["name"] not in ("remember", "forget")]
    return tools + [
        tool("speak", "Say something out loud on the Google speaker at home and report whether it was really said "
             "(status spoken, failed, interrupted or queued). During the sleeping period it's held and said in the "
             "morning instead.", {"text": TEXT}),
        tool("radio_voice", "Claude Desktop only: switch how John sounds between his 1920s radio announcer voice and "
             "his normal voice (only the sound changes, never his words). Remembered through restarts. He says one "
             "short line in the new voice so Aden hears it took (held until morning in the sleeping period).",
             {"on": {"type": "boolean", "description": "true for the radio voice, false for his normal voice"}}),
        tool("mute_john", "Mute or unmute John's microphone. While muted he can't be woken by \"Hey John\" at all "
             "(saying \"stop\" to a ringing alarm still works); it stays as set until it's switched back, from here, "
             "the wall's Mic button or the phone.",
             {"muted": {"type": "boolean", "description": "true to mute, false to let him hear again"}}),
        tool("home_status", "The time at home, whether the sleeping period is on, whether the phone is home, and "
             "what's ringing."),
        tool("card_preview", "Claude Desktop only: draw wall cards before they go up, with the wall's own drawing "
             "kit, at their real size and in their slot (small, medium and wide cards sit where they will on the "
             "wall as it is now). Send a JSON array of 2 or 3 card specs (as for the cards tool) for layout options "
             "side by side, then one spec (the one Aden picked) to see it on a picture of his 800x480 wall. Returns "
             "artifact_html: show it in THIS chat as an artifact; never publish it or save it anywhere else. Push "
             "only after he says to (desktop_card).",
             {"specs": {"type": "string", "description": "A JSON array of card specs"}}),
        tool("desktop_card", "Claude Desktop only: put a card on the wall after Aden approved its preview. Bigger "
             "cards than John's: several pieces and sources, charts, pictures, any size and slot (see the cards "
             "tool), a feed source for any free public JSON. A custom piece {\"type\": \"custom\", \"html\"} is only "
             "for what the kit's pieces can't draw, at any size (it fills the card under its label row): EVERY "
             "time you would write or change its code, first ask \"This needs custom code because ___. OK?\" and "
             "only after he says yes send the spec with \"asked\": true. Custom code draws only: it has no "
             "internet; with window.addEventListener('message', ...) it gets event.data.values (the card's latest), "
             "event.data.history (the last 7 days: [[time, {field: value}], ...], up to 100 points; "
             "\"history_fields\": [...] on the piece keeps only those) and event.data.size (px), and a new message "
             "each time the values change while the code keeps running. It's the wall's Custom card: always named Custom, "
             "it replaces the last one.",
             {"spec": {"type": "string", "description": "The card as JSON (see the cards tool)"}}),
        tool("john_rules", "Aden's rules for John (how he talks and answers, on top of his built-in style): every "
             "rule with its number, category, words, when it applies and whether it's on, plus artifact_html, an "
             "organized page of them. Show the rules by publishing artifact_html as the artifact titled \"John's "
             "rules\" (update that one if it exists, never a second); do the same after every change."),
        tool("add_john_rule", "Add a rule for John. Claude checks it against the others first: if it clashes, nothing "
             "is saved and the clashing rules come back, so tell Aden and ask whether to replace them (send their "
             "numbers in replace), keep both (keep_both true) or drop the new one.", RULE_FIELDS | {
                 "replace": {"type": "string", "description": "Numbers of rules to remove in its place, like '3' or "
                                                              "'3, 5'; empty for none"},
                 "keep_both": {"type": "boolean", "description": "Save it even though it clashes"}}),
        tool("edit_john_rule", "Change a rule's words, category or when it applies (empty fields stay as they are; "
             "always: true makes it apply all the time). Checked for clashes like a new rule.", RULE_FIELDS | {
                 "id": {"type": "integer"}, "always": {"type": "boolean"},
                 "keep_both": {"type": "boolean", "description": "Save it even though it clashes"}}),
        tool("switch_john_rule", "Turn one of John's rules on or off without deleting it.",
             {"id": {"type": "integer"}, "on": {"type": "boolean"}}),
        tool("remove_john_rule", "Delete one of John's rules.", {"id": {"type": "integer"}}),
    ] + repair_tool_definitions()

# Claude's repair tools (the Claude app only, through the connector; never John's, whose own list has to stay small):
# see what's broken in Nestor and fix it. None is strict: Nestor checks their inputs itself.
def repair_tool_definitions():
    part = "; empty otherwise"
    return [
        tool("health", "START HERE whenever something in Nestor seems wrong, missing or out of date (no weather, an "
             "empty card, no alerts, John not answering, an old calendar). One call shows every background job and "
             "data feed (" + ", ".join(repair.FEEDS) + "): its state (ok, stale, broken or off), its last success, "
             "its last error with the message, and its next run, broken ones first. Then call logs for the reason, "
             "refresh or restart to fix it, and health again to confirm.",
             {"component": {"type": "string", "description": "One job or feed to look at; empty for all of them"}},
             strict=False),
        tool("logs", "After health: the last lines of Nestor's own log, to see WHY something is broken. Filter by "
             "component (a job or feed's name from health) and by level; secrets (keys, tokens, passwords) are "
             "always hidden.",
             {"lines": {"type": "integer", "description": "How many, 1 to 200; 0 for the usual 50"},
              "component": {"type": "string", "description": "A job or feed's name, like weather or john; empty for "
                                                             "the whole log"},
              "level": {"type": "string", "enum": [""] + list(repair.LEVELS),
                        "description": "The least serious level to show, e.g. warning for warnings and errors; empty "
                                       "for everything"}}, strict=False),
        tool("refresh", "After health and logs: run one feed or job right now, without waiting for its next turn, "
             "and get its result or its error in plain words. Try it before restart. Noted in the recent alerts.",
             {"component": {"type": "string", "enum": list(repair.CAN_REFRESH)}}, strict=False),
        tool("restart", "When refresh didn't fix it: restart one part of Nestor (it reads config.yaml and .env "
             "again, so a fixed setting or key takes effect), or the whole service (component: service; only where "
             "the board's service starts it again, and John needs a minute or two to come back). Says how the part "
             "is afterwards; after a restart of the service, call health to confirm it came back. Ask the user "
             "before restarting the whole service. Noted in the recent alerts.",
             {"component": {"type": "string", "enum": list(repair.CAN_RESTART)}}, strict=False),
        tool("config_check", "Which settings, API keys and sign-ins Nestor has, which are missing, the wrong shape, "
             "or were refused the last time they were used, and whether home_location is a place the weather service "
             "knows. Never shows a key or a password. Use it when health or logs point at a key, a sign-in or a "
             "setting."),
        tool("clear_cache", "Clear the kept data of one feed so it's fetched fresh (weather: forecasts and looked-up "
             "places; buses: the Rutgers timetable; trains: the station list and kept boards; cards: downloaded "
             "pictures; speech: generated audio). Use it when a feed keeps showing wrong or old data after a "
             "refresh. Never touches settings, keys, sign-ins or the user's own data. Noted in the recent alerts.",
             {"component": {"type": "string", "enum": list(repair.CAN_CLEAR)}}, strict=False),
    ]

# Cut a tool result to a sensible size for one answer
def trimmed(text):
    return text if len(text) <= MAX_TOOL_RESULT else text[:MAX_TOOL_RESULT] + " [cut short]"

# Runs John's tools against the rest of Nestor
class JohnTools:
    # Keep the announcer (for speaking and volume), the settings, and the NJ Transit account (None without one)
    def __init__(self, announcer, settings, rail=None):
        self.announcer = announcer
        self.settings = settings
        self.rail = rail
        self.showed_look = False  # Set when a tool just showed a look on the lights, so John waits longer for a reply
        self.definitions = tool_definitions() + [WEB_SEARCH]

    # The line John sees before what the user said: the time, the sleeping period, whether the phone is home,
    # and (at the start of a conversation) what John remembers
    def context(self, now, first_turn):
        asleep = self.announcer.quiet_hours.is_quiet(now)
        phone = "home" if datebook.phone_home(now) else "not home"
        line = (f"[Now: {now.strftime('%A, %B')} {now.day}, {now.year}, {spoken_clock(now.time())}. "
                f"Sleeping period: {'on' if asleep else 'off'}. Phone: {phone}.")
        ringing = timers.scheduler.ringing if timers.scheduler else None

        # Say what's ringing, so "stop" or "turn it off" makes sense
        if ringing:
            line += f" Ringing now: {timers.ring_line(ringing, now)}"
        wall_line = wall_live.describe_screen(now)

        # Say what's on the wall, so "close that" or "scroll down" make sense
        if wall_line:
            line += f" {wall_line}"
        asked = card_types.describe_asking()

        # Say what a card is asking, so the answer goes to it
        if asked:
            line += f" {asked}"

        # Memories only need saying once per conversation
        if first_turn:
            facts = [known["fact"] for known in memory.read_memory()]
            line += " You remember: " + ("; ".join(facts) if facts else "nothing yet") + "."
        return line + "]"

    # Run one tool call from Claude and return its tool_result block (errors go back as is_error results)
    def run(self, block):
        # A failing tool tells Claude what went wrong instead of stopping the answer
        try:
            result = self.call(block.name, block.input)
            return {"type": "tool_result", "tool_use_id": block.id, "content": trimmed(result)}
        except Exception as error:
            log.info("John's %s failed: %s", block.name, error)
            return {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {error}", "is_error": True}

    # Do what a tool asks and return the result as text
    def call(self, name, arguments):
        # Each tool by name
        if name == "datebook_overview":
            return self.datebook_overview()
        elif name == "datebook_action":
            item_id = arguments["id"].strip()
            item = int(item_id) if item_id.isdigit() else item_id
            action = arguments["action"]

            # Crossing off, bringing back and to-dos happen at once; the rest wait for the phone
            if action == "done":
                return json.dumps(datebook.cross_off(item))
            elif action == "undone":
                return json.dumps(datebook.bring_back(item))
            elif action == "todo":
                return json.dumps({"added": datebook.new_todo(arguments["text"], arguments.get("day") or "")})
            queued = datebook.add_action(action, item or None, arguments["text"] or None)
            return json.dumps({"queued": queued, "phone_home": datebook.phone_home()})
        elif name == "find_my_phone":
            return json.dumps(phone_finder.ring())
        elif name == "add_reminder":
            moment = datetime.datetime.fromisoformat(arguments["at"])

            # Reminders must be in the future
            if moment <= datetime.datetime.now():
                raise ValueError("that time has already passed")
            reminder = reminders.add_reminder(arguments["text"], moment)
            return json.dumps({"added": reminder, "said_as": spoken_moment(moment),
                               "during_sleeping_period": self.announcer.quiet_hours.is_quiet(moment)})
        elif name == "list_reminders":
            return json.dumps(reminders.reminders_data())
        elif name == "delete_reminder":
            return json.dumps({"deleted": reminders.delete_reminder(arguments["id"])})
        elif name == "start_my_day":
            routines.start_my_day(self.announcer, self.settings)
            return "Started the day: the briefing is being read aloud now. Reply with nothing."
        elif name == "goodnight":
            briefing = routines.goodnight(self.announcer, self.settings)
            return f"Goodnight done: quiet until {briefing['quiet_until']}. Reply with nothing."
        elif name == "briefing":
            briefing = build_briefing(self.settings, day=arguments["day"])
            problem = briefing["weather_problem"]
            return briefing["text"] + (f" [Weather problem: {problem}]" if problem else "")
        elif name == "set_volume":
            return self.set_volume(arguments["percent"])
        elif name == "recent_alerts":
            count = max(1, min(10, arguments["count"]))
            return json.dumps(list(reversed(read_history()))[:count])
        elif name == "set_timer":
            added = timers.add_timer(arguments["minutes"] * 60, arguments["label"])
            card_types.open_live(card_types.read_state(), "timer", datetime.datetime.now())
            return json.dumps({"set": added})
        elif name == "set_alarm":
            alarm = timers.add_alarm(arguments["time"], arguments["label"], arguments["date"], arguments["days"])
            card_types.open_live(card_types.read_state(), "alarm", datetime.datetime.now())
            return json.dumps({"set": alarm, "next_rings": timers.next_ring(alarm, datetime.datetime.now()).isoformat(
                timespec="minutes")})
        elif name == "list_timers":
            return json.dumps(timers.timers_data())
        elif name == "cancel_timer":
            return json.dumps({"cancelled": timers.cancel(arguments["id"])})
        elif name in ("stop_ringing", "snooze"):
            ringing = timers.scheduler.stop() if name == "stop_ringing" else timers.scheduler.snooze(
                arguments["minutes"] or timers.SNOOZE_MINUTES)
            return json.dumps({"done": ringing, "note": "" if ringing else "nothing was ringing"})
        elif name == "start_study_session":
            return json.dumps(study.start_session(arguments.get("focus") or "", arguments.get("break") or "",
                                                  arguments.get("start") or "", arguments.get("end") or "",
                                                  bool(arguments.get("replace"))))
        elif name == "study_session_status":
            return json.dumps(study.status())
        elif name == "change_study_session":
            return json.dumps(study.change_session(arguments.get("end") or "", arguments.get("card") or ""))
        elif name == "end_study_session":
            return json.dumps(study.end_session())
        elif name == "next_buses":
            return self.next_buses(arguments["from_stop"], arguments.get("route", ""), arguments.get("to_stop", ""))
        elif name == "next_trains":
            return self.next_trains(arguments["from_station"], arguments["to_station"], arguments["reverse"])
        elif name in ("set_lights", "preview_mood", "adjust_mood", "save_mood", "list_moods", "use_mood",
                      "delete_mood", "rename_mood", "lights_status", "mood_asks_colors"):
            return self.lights(name, arguments)
        elif name in ("play_music", "music_control"):
            return self.music(name, arguments)
        elif name == "plan_journey":
            return self.plan_journey(arguments)
        elif name == "make_journey_plan":
            plan = journeys.as_plan(arguments.get("title", ""))
            datebook.add_action("add_journey", text=json.dumps(plan))
            phone = "home" if datebook.phone_home(datetime.datetime.now()) else "not home (it's sent when it's back)"
            return json.dumps({"sent_to_datebook": plan, "phone": phone})
        elif name in ("john_rules", "add_john_rule", "edit_john_rule", "switch_john_rule", "remove_john_rule"):
            return self.rules(name, arguments)
        elif name == "card_preview":
            return json.dumps({"artifact_html": wall_cards.preview_html(json.loads(arguments["specs"])),
                               "show": "as an artifact in this chat only; never publish it"})
        elif name == "desktop_card":
            return json.dumps(card_types.make_custom(arguments["spec"], datetime.datetime.now(), allow_custom=True,
                                                     made_by="desktop"))
        elif name == "cards":
            return json.dumps(self.cards(arguments["action"], arguments.get("type") or "", arguments.get("answers") or {},
                                         arguments.get("spec") or "", arguments.get("name") or "",
                                         arguments.get("value") or ""), default=str)
        elif name == "wall_control":
            return json.dumps(self.wall(arguments["action"], str(arguments.get("target") or "").strip().lower(),
                                        int(arguments.get("minutes") or 0)))
        elif name == "show_on_wall":
            return json.dumps({"shown": wall_live.show(arguments["view"])})
        elif name == "show_trip":
            return json.dumps(self.show_trip(str(arguments.get("which") or "")))
        elif name == "speak":
            status = self.announcer.alert(arguments["text"], "claude", wait_seconds=SPEAK_WAIT_SECONDS)
            notes = {"failed": "The speaker didn't play it; health and logs (speaker) say why.",
                     "queued": "Still waiting its turn on the speaker; it hasn't been said yet.",
                     "interrupted": "John was called over it, so it wasn't said in full."}
            return json.dumps({"status": status, "note": notes.get(status, "")})
        elif name == "radio_voice":
            radio_voice.set_style("radio" if arguments["on"] else "normal")
            line = "Back on the wireless." if arguments["on"] else "Normal voice it is."
            return json.dumps({"voice": radio_voice.style(), "said": self.announcer.alert(line, "claude")})
        elif name == "mute_john":
            return json.dumps({"muted": mic_mute.set_muted(arguments["muted"], "Claude")})
        elif name == "home_status":
            return self.context(datetime.datetime.now(), first_turn=False)
        elif name in ("health", "logs", "refresh", "restart", "config_check", "clear_cache"):
            return repair.run(name, arguments)
        elif name == "remember":
            return json.dumps({"remembered": memory.remember(arguments["fact"])})
        elif name == "forget":
            return json.dumps({"forgotten": memory.forget(arguments["about"])})
        else:
            raise ValueError(f"no tool called {name}")

    # Open one trip's card on the wall (by words of its name, else the next trip), and return what John needs to say
    # about it: its name, dates, how far off, the leave line, the flight's status and each day's steps (or why not)
    def show_trip(self, which):
        from nestor import wall as wall_screens  # Imported here only: the wall's module loads its train and weather parts
        now = datetime.datetime.now()
        snapshot = datebook.read_state(now)
        trips = sorted([trip for trip in (snapshot.get("lists") or {}).get("trips") or [] if isinstance(trip, dict)],
                       key=lambda trip: str(trip.get("start") or ""))
        wanted = [word for word in which.lower().replace("'s", "").split() if word not in TRIP_FILLER]
        matched = [trip for trip in trips if all(word in str(trip.get("title") or "").lower() for word in wanted)]

        # No trip by that name (or none at all)
        if not matched:
            return {"error": f"There's no trip called {which!r} in Datebook" if wanted else "No trips coming up",
                    "trips": [trip.get("title") or "" for trip in trips]}
        card = wall_screens.whole_trip(matched[0], snapshot.get("events") or [], [], now, trip_watch.changes())
        wall_live.show("tripcard", {"id": card["id"]})
        days = [f"{day['day']}: " + "; ".join(f"{step['time']} {step['title']}".strip() for step in day["steps"])
                for day in card["days"]]
        return {"shown": card["title"], "dates": card["dates"], "away": card["away"], "leave": card["leave"],
                "flight": (card["status"] or {}).get("text", ""), "days": days}

    # Plan a journey from what John was asked, show it on the wall, and return its one-line summary and steps (or why
    # it couldn't be planned)
    def plan_journey(self, arguments):
        now = datetime.datetime.now()

        # A time said as HH:MM (today, or tomorrow once it's past) or in full; None when it's empty or odd
        def moment(text):
            text = str(text or "").strip()

            # Empty, a full time, or a clock time
            try:
                if not text:
                    return None
                elif "T" in text:
                    return datetime.datetime.fromisoformat(text)
                hour, minute = (int(part) for part in text.split(":"))
                at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                return at if at > now else at + datetime.timedelta(days=1)
            except ValueError:
                return None

        # A journey that can't be planned says why instead
        try:
            journey = journeys.plan(self.settings, arguments["to"], arguments.get("mode", "transit"),
                                    arguments.get("only", ""), moment(arguments.get("leave_at")),
                                    moment(arguments.get("arrive_by")), arguments.get("first_by", ""),
                                    arguments.get("station", ""), arguments.get("asked", ""))
        except Exception as error:
            log.warning("Journey to %r couldn't be planned: %s", arguments.get("to"), error)
            return json.dumps({"error": str(error)})
        wall_live.show("journey", journeys.wall_screen(now))
        return json.dumps({"summary": journeys.summary(journey), "place": journey["name"],
                           "minutes": journey["minutes"],
                           "steps": [f"{journeys.clock(step['starts'])} {step['title']} ({step['under']})".rstrip(" ()")
                                     for step in journey["steps"]]})

    # Aden's rules for John: list them (with the artifact page), add, change, switch or remove one; new and changed
    # rules are checked for clashes by Claude first
    def rules(self, name, arguments):
        # A bad rule (unknown category, odd time, no such number) says why
        try:
            if name == "john_rules":
                rules = john_rules.read_rules()
                return json.dumps({"rules": [dict(rule, when=john_rules.when_text(rule)) for rule in rules],
                                   "artifact_html": john_rules.page_html(rules)})
            elif name == "switch_john_rule":
                return json.dumps({"switched": john_rules.switch_rule(arguments["id"], arguments["on"])})
            elif name == "remove_john_rule":
                return json.dumps({"removed": john_rules.remove_rule(arguments["id"])})
            rule_id = arguments.get("id") if name == "edit_john_rule" else None
            text = arguments.get("text") or (john_rules.find_rule(john_rules.read_rules(), rule_id)["text"]
                                             if rule_id else "")
            replace = [int(number) for number in str(arguments.get("replace") or "").replace(",", " ").split()]
            found = [] if arguments.get("keep_both") else [number for number in john_rules.clashes(
                self.claude(), self.settings.get("john_model", "claude-opus-5-5"), text,
                john_rules.read_rules(), rule_id) if number not in replace]

            # A clash stops it until Aden says what to do
            if found:
                return json.dumps({"saved": False, "clashes_with": [rule for rule in john_rules.read_rules()
                                                                    if rule["id"] in found]})
            fields = (arguments.get("category", ""), arguments.get("text", ""), arguments.get("from", ""),
                      arguments.get("to", ""), arguments.get("nestor_time", ""), arguments.get("days", ""))

            # Add it (removing the ones it replaces), or change the one named
            if name == "add_john_rule":
                for number in replace:
                    john_rules.remove_rule(number)
                return json.dumps({"saved": True, "rule": john_rules.add_rule(*fields)})
            if arguments.get("always"):
                john_rules.clear_times(rule_id)
            return json.dumps({"saved": True, "rule": john_rules.edit_rule(rule_id, *fields)})
        except (ValueError, KeyError) as error:
            return json.dumps({"error": str(error)})

    # A Claude client for checking rules (made once, with Nestor's own key; None without one)
    def claude(self):
        # Made the first time it's needed
        if not hasattr(self, "rules_client"):
            key = load_secrets().get("ANTHROPIC_API_KEY")
            self.rules_client = anthropic.Anthropic(api_key=key) if key else None
        return self.rules_client

    # Datebook's copy, cut down to what answers need, with Canvas titles as they should be said (no course codes) and
    # each class's nickname in "class"
    def datebook_overview(self):
        state = datebook.read_state()
        lists = dict(state["lists"]) if isinstance(state["lists"], dict) else {}
        lookup = datebook.class_lookup(state, self.settings.get("class_names"))
        lists["assignments"] = self.spoken_items(lists.get("assignments"), lookup)
        overview = {part: state.get(part) for part in ("notes", "reminders", "todos", "trip")}
        overview.update(events=self.spoken_items(state.get("events"), lookup),
                        waiting=self.spoken_items(state.get("waiting"), lookup), lists=lists)
        overview.update(phone_home=state["phone_home"], copy_is_old=state["stale"], updated=state.get("updated"),
                        has_calendar=state["has_calendar"], connected=state["connected"])
        return json.dumps(overview)

    # Snapshot items with their title as it should be said and their class nickname (if they're from Canvas); lookup
    # is from datebook.class_lookup
    def spoken_items(self, items, lookup=None):
        spoken = []

        # Each readable item, with its title replaced by the spoken one
        for item in items or []:
            # Skip anything that isn't an item
            if isinstance(item, dict):
                said = datebook.with_spoken_title(item, self.settings.get("class_names"), lookup)
                said["title"] = said.pop("title_spoken")
                spoken.append(said)
        return spoken

    # The Spotify tools
    def music(self, name, arguments):
        # Spotify needs setting up first
        if not spotify.music or not spotify.music.signed_in():
            raise RuntimeError("Spotify isn't set up yet (it needs SPOTIFY_CLIENT_ID in .env and a sign-in on the PC)")

        # Play something, check what's playing, or a control
        if name == "play_music":
            return json.dumps(spotify.music.play(arguments["query"].strip(), arguments["kind"],
                                                 arguments["device"].strip()))
        elif arguments["action"] == "now_playing":
            now = spotify.music.what_is_playing()
            return json.dumps({key: now[key] for key in ("playing", "track", "artists")})  # Only what John says
        else:
            return json.dumps(spotify.music.control(arguments["action"]))

    # The Govee light tools
    def lights(self, name, arguments):
        lights = govee.lights

        # Saved moods are kept even without lights; showing anything needs them
        if name == "list_moods":
            # The phone's Moods list also needs the saved colours, brightness and when it was saved
            return json.dumps([dict({"name": mood["name"], "colors": "asked each time" if mood.get("ask_colors") else
                                     mood["colors"], "effect": mood["effect"], "speed": mood["speed"],
                                     "brightness": mood.get("brightness", 70), "saved_colors": mood["colors"],
                                     "asks_for_colors": bool(mood.get("ask_colors")), "saved": mood.get("saved", "")},
                                    **({"animation": mood["animation"]} if mood.get("animation") else {}))
                               for mood in govee.read_moods()])
        elif name == "delete_mood":
            return json.dumps({"deleted": govee.delete_mood(arguments["name"])})
        elif name == "rename_mood":
            mood = govee.rename_mood(arguments.get("name", ""), arguments.get("new_name", ""))
            return json.dumps({"renamed": mood["name"]})
        elif name == "mood_asks_colors":
            mood = govee.set_ask_colors(arguments["name"], arguments["ask"])

            # Only a saved mood can change
            if not mood:
                raise ValueError(f"no saved mood called {arguments['name']!r}; saved: "
                                 f"{', '.join(saved['name'] for saved in govee.read_moods()) or 'none'}")
            return json.dumps({"mood": mood["name"], "asks_for_colors": mood["ask_colors"]})
        elif not lights or not lights.devices:
            raise RuntimeError("no Govee lights found on the Wi-Fi (is LAN Control on in the Govee app?)")
        elif name == "lights_status":
            return json.dumps(lights.describe())
        elif name == "set_lights":
            color = govee.parse_color(arguments["color"]) if arguments["color"] else None

            # A colour must be one Nestor knows
            if arguments["color"] and not color:
                raise ValueError(f"unknown colour {arguments['color']!r}; use a name or #rrggbb")
            power = {"on": True, "off": False}.get(arguments["power"])
            lights.set_lights(power, color, max(0, arguments["white_kelvin"]), max(0, arguments["brightness"]),
                              arguments["lights"])
            return json.dumps({"done": True})
        elif name == "preview_mood":
            # Not a strict tool, so anything missing or unknown gets the usual default
            mood = {"name": str(arguments.get("name") or "New look"), "colors": list(arguments.get("colors") or []),
                    "effect": arguments.get("effect") if arguments.get("effect") in govee.EFFECTS else "steady",
                    "speed": arguments.get("speed") if arguments.get("speed") in govee.SPEEDS else "medium",
                    "brightness": int(arguments.get("brightness") or 70)}
            animation = str(arguments.get("animation") or "").strip()

            # A strip animation is checked before anything changes
            if animation:
                mood["animation"] = strip_animation.check_animation(animation, lights.places)
            lights.set_mood(mood, arguments.get("lights", ""))
            self.showed_look = True
            return json.dumps({"showing": mood["name"]})
        elif name == "adjust_mood":
            # Not a strict tool: only what's given (and known) changes
            changes = {key: arguments[key] for key in ("colors", "name", "brightness") if arguments.get(key)}
            changes.update({key: arguments[key] for key, known in (("effect", govee.EFFECTS), ("speed", govee.SPEEDS))
                            if arguments.get(key) in known})
            animation = str(arguments.get("animation") or "").strip()

            # A new animation (checked first), none to take it away, or nothing to keep it
            if animation.lower() == "none":
                changes["animation"] = None
            elif animation:
                changes["animation"] = strip_animation.check_animation(animation, lights.places)
            mood = lights.adjust_mood(changes, arguments.get("lights", ""))
            self.showed_look = True
            return json.dumps({"showing": mood})
        elif name == "save_mood":
            entry = lights.mood_for(arguments["lights"])

            # Only a mood that's showing can be saved
            if not entry:
                raise ValueError("no mood is showing on those lights to save")
            return json.dumps({"saved": govee.save_mood(entry["mood"], arguments["name"])["name"]})
        else:
            mood = govee.find_mood(arguments["name"])

            # Unknown names get the list back
            if not mood:
                raise ValueError(f"no saved mood called {arguments['name']!r}; saved: "
                                 f"{', '.join(saved['name'] for saved in govee.read_moods()) or 'none'}")
            colors = [color.strip() for color in arguments.get("colors") or [] if color.strip()]

            # A mood that asks for colours waits for them (the lights don't change until then); chosen colours are
            # checked and used just this time
            if mood.get("ask_colors") and not colors:
                return json.dumps({"needs_colors": True, "mood": mood["name"], "note": "Nothing changed yet. Ask the "
                                   "user which colours they want (1 to 4, names or hex), then call use_mood again "
                                   "with them."})
            elif colors:
                unknown = [color for color in colors if not govee.parse_color(color)]

                # Between 1 and 4 colours Nestor knows
                if len(colors) > 4:
                    raise ValueError("a mood takes 1 to 4 colours")
                elif unknown:
                    raise ValueError(f"unknown colour {unknown[0]!r}; use a name or #rrggbb")
                mood = dict({key: value for key, value in mood.items() if key != "ask_colors"}, colors=colors)
            lights.set_mood(mood, arguments.get("lights") or "")
            self.showed_look = True
            return json.dumps({"showing": mood["name"]})

    # Change the speaker's volume (Nestor and John speak at it too)
    def set_volume(self, percent):
        level = max(0, min(100, percent)) / 100
        self.announcer.speaker.set_volume(level)
        return json.dumps({"percent": round(level * 100)})

    # John's cards (see the cards tool): fill a type's card (Nestor asks for what's missing), close one, save, rename or
    # delete a quick pick, or say what's up; returns what happened
    def cards(self, action, kind, answers, spec, name, value):
        now = datetime.datetime.now()
        answers = {key: str(answer) for key, answer in (answers or {}).items()}

        # Each action by name
        if action == "show" and answers.get("pick"):
            return card_types.use_pick(answers["pick"], now=now, by="voice")
        elif action == "show" and kind == "custom" and spec:
            return card_types.make_custom(spec, now)
        elif action == "show":
            return card_types.request(kind, answers, by="voice", now=now)
        elif action == "close":
            return card_types.close(kind, now)
        elif action == "save_pick":
            return {"saved": card_types.save_pick(kind, name, now)["name"]}
        elif action in ("rename_pick", "delete_pick"):
            return card_types.change_pick(name, action.split("_")[0], value)
        elif action in ("list", "read"):
            up = [card for card in card_types.describe_up(now) if action == "list" or card["type"] == kind]
            return {"up": up, "quick_picks": {card_types.TYPES[key]["name"]: [pick["name"] for pick in picks]
                                              for key, picks in card_types.read_state()["picks"].items()}}
        raise ValueError(f"can't {action} a card")

    # Start the Nestor timer behind each timer piece of a card (a timer card is a real timer that rings)
    def start_timers(self, card):
        # Each timer piece
        for piece in card.get("pieces") or []:
            # Only timers with a length
            if piece.get("type") == "timer" and piece.get("minutes"):
                timers.add_timer(float(piece["minutes"]) * 60, piece.get("label") or card.get("name", ""))

    # Work the wall like a finger would (see the wall_control tool); returns what was done (or what's on the wall), and
    # remembers how to undo it
    def wall(self, action, target, minutes):
        now = datetime.datetime.now()
        state = wall_live.tweaks(now)
        midnight = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time())

        # A time some minutes from now (or the usual number), as the tweaks keep it
        def later(usual):
            return (now + datetime.timedelta(minutes=minutes or usual)).isoformat(timespec="seconds")

        # Look first, or undo; everything else changes the wall
        if action == "whats_on":
            return {"wall": wall_live.describe_screen(now) or "the wall hasn't said what it shows yet"}
        elif action == "undo":
            return {"undone": wall_live.undo_last() or "nothing to undo"}
        elif action == "open" and target in WALL_SCREENS:
            wall_live.show(WALL_SCREENS[target])
            done, undo = f"opened the {target} screen", [("show", {"view": "close"})]
        elif action == "close":
            shown = wall_live.screen.get("open")
            wall_live.show("close")
            done, undo = "closed it", [("show", {"view": shown})] if shown in wall_live.WALL_VIEWS else []
        elif action == "flip_trains":
            wall_live.set_tweaks(flipped=not state["flipped"], station="", station_until="")
            wall_live.show("trains")
            done = "flipped the Trains screen " + ("back" if state["flipped"] else "to the way back")
            undo = [("tweaks", {"flipped": state["flipped"]})]
        elif action == "trains_from" and self.rail:
            code = trains.find_station(self.rail.stations(), target)

            # A station has to be found
            if not code:
                raise ValueError(f"no NJ Transit station matches {target}")
            wall_live.set_tweaks(station=code, station_until=later(10))
            wall_live.show("trains")
            done, undo = f"opened the Trains screen for {target}", [("tweaks", {"station": "", "station_until": ""})]
        elif action == "list":
            key = target if target in ("bills", "assignments", "trips", "packages") else ""
            wall_live.send("list", key=key)
            done, undo = f"opened {target or 'the lists'}", [("show", {"view": "close"})]
        elif action == "week":
            ahead = target.startswith("next")
            wall_live.send("week", ahead=ahead)
            done, undo = f"opened {'next' if ahead else 'this'} week", [("show", {"view": "close"})]
        elif action == "train_stops":
            wall_live.send("stops", time=target)
            done, undo = f"opened the stops for the {target}", [("stops", {"time": ""})]
        elif action == "scroll":
            way = "up" if target.startswith("up") else "down"
            wall_live.send("scroll", way=way)
            done, undo = f"scrolled {way}", [("scroll", {"way": "down" if way == "up" else "up"})]
        elif action in ("off", "wake"):
            wall_live.set_tweaks(off_until=later(60) if action == "off" else "")

            # Waking also shows the wall over the night clock for a while
            if action == "wake":
                wall_live.send("wake")
            done = f"turned the screen off for {minutes or 60} minutes" if action == "off" else "woke the wall"
            undo = [("tweaks", {"off_until": state["off_until"]})]
        elif action in ("dim", "bright"):
            wall_live.set_tweaks(dim_until=later(60) if action == "dim" else "")
            done = "dimmed the wall" if action == "dim" else "set it back to full brightness"
            undo = [("tweaks", {"dim_until": state["dim_until"]})]
        elif action in ("hide", "unhide") and target in RAIL_NAMES:
            hidden = dict(state["hidden"])
            hidden.pop(RAIL_NAMES[target], None)

            # Hiding lasts until midnight
            if action == "hide":
                hidden[RAIL_NAMES[target]] = midnight.isoformat(timespec="seconds")
            wall_live.set_tweaks(hidden=hidden)
            done = f"{'hid' if action == 'hide' else 'brought back'} {target}"
            undo = [("tweaks", {"hidden": state["hidden"]})]
        elif action == "keep_on":
            wall_live.set_tweaks(awake_until=later(0) if minutes else midnight.isoformat(timespec="seconds"))
            done, undo = "kept the wall on", [("tweaks", {"awake_until": state["awake_until"]})]
        else:
            raise ValueError(f"can't {action} {target} on the wall".replace("  ", " "))
        wall_live.remember(done, undo)
        return {"done": done}

    # The next Rutgers buses from a stop (on a route, toward a stop, when given), with their live delays
    def next_buses(self, from_stop, route, to_stop):
        # A stop that can't be found, or no timetable, says why
        try:
            found = campus_buses.next_buses(from_stop, route, to_stop)
        except ValueError as error:
            return json.dumps({"error": str(error)})
        return json.dumps({"stop": found["stop"], "to": found["to"], "buses": [
            {"route": bus["route"], "toward": bus["toward"], "due": journeys.clock(bus["expected"]),
             "scheduled": journeys.clock(bus["scheduled"]), "minutes_late": bus["minutes_late"],
             "arrives": journeys.clock(bus["arrives"]) if bus["arrives"] else "", "live": bus["live"]}
            for bus in found["buses"]]})

    # The next trains for the saved trip (Datebook's, else train_from and train_to in config.yaml) or the stations
    # asked about, from NJ Transit's live board
    def next_trains(self, from_station, to_station, reverse):
        # Live trains need the NJ Transit account
        if not self.rail:
            raise RuntimeError("no NJ Transit account: add NJT_USERNAME and NJT_PASSWORD to .env")
        stations = self.rail.stations()
        trip = datebook.read_state().get("trip") or {}
        from_code = trains.find_station(stations, from_station) if from_station.strip() else (
            trip.get("from") or self.settings.get("train_from", ""))
        to_code = trains.find_station(stations, to_station) if to_station.strip() else (
            trip.get("to") or self.settings.get("train_to", ""))

        # Both ends are needed, and reverse swaps them
        if not from_code or not to_code:
            raise ValueError("no trip: name both stations, or set train_from and train_to in config.yaml")
        elif reverse:
            from_code, to_code = to_code, from_code
        next_trains = trains.trains_to(self.rail.departures(from_code), to_code)
        return json.dumps({"from": stations.get(from_code, from_code), "to": stations.get(to_code, to_code),
                           "trains": [{"departs": train["departs"].strftime("%H:%M") if train["departs"] else "",
                                       "track": train["track"], "minutes_late": train["minutes_late"],
                                       "status": train["status"], "said_as": trains.spoken_train(train, spoken_clock),
                                       "arrives": trains.arrival_at(train, to_code).strftime("%H:%M")}
                                      for train in next_trains]})

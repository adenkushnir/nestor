# Nestor's local web server: serves audio to the speaker, takes messages from other programs, and offers reminders,
# the briefing and recent alerts as JSON (for the phone page, Datebook and the wall display)
import datetime
import json
import logging
import os
from flask import Flask
from flask import Response
from flask import jsonify
from flask import redirect
from flask import request
from flask import send_from_directory
from nestor import card_types
from nestor import health
from nestor import mic_mute
from nestor import repair
from nestor import datebook
from nestor import govee
from nestor import office
from nestor import phone_finder
from nestor import reminders
from nestor import routines
from nestor import spotify
from nestor import study
from nestor import timers
from nestor import wall_cards
from nestor import wall_live
from nestor.announcer import MAX_TEXT_LENGTH
from nestor.announcer import read_history
from nestor.briefing import DAYS
from nestor.briefing import build_briefing
from nestor.config import CACHE_DIR
from nestor.config import DATA_DIR
from nestor.config import load_secrets
from nestor.john_tools import JohnTools
from nestor.john_tools import connector_tool_definitions
from nestor.mood_chat import MoodChat
from nestor.quiet import QuietHours
from nestor.spoken import speakable
from nestor.spoken import spoken_moment
from nestor.trains import RailData
from nestor.wall import Wall
from nestor.when import parse_when
WAIT_TIMEOUT_SECONDS = 180
MAX_REQUEST_BYTES = 1_000_000  # Datebook's snapshot is the biggest thing sent in
HEARTBEAT_SECONDS = 25  # The live feed sends a keep-alive this often, so idle connections aren't cut
LIVE_CHECK_SECONDS = 2  # The wall's live feed also looks for changes nobody announced (the sleeping period) this often
LOCAL_ADDRESSES = ("127.0.0.1", "::1")
PAGES_DIR = os.path.join(os.path.dirname(__file__), "pages")  # Web pages Nestor shows, like the wall screen's
WALL_DIR = os.path.join(PAGES_DIR, "wall")  # The wall display's page, pictures and fonts
GAMING_CLIPS_DIR = os.path.join(DATA_DIR, "gaming-clips")  # The gaming screen's GIFs (never committed)
CLIP_TYPES = (".gif", ".webp")
log = logging.getLogger(__name__)

# Read the request's JSON object or form fields; returns (payload, error response or None). Bodies that aren't UTF-8
# are read as Windows text, because Git Bash's curl sends characters like "·" in the Windows code page.
def read_body():
    # Form posts (and requests without a JSON body) are read as they are
    if not request.is_json:
        return request.form, None
    raw = request.get_data()

    # UTF-8 first, Windows text if that fails
    try:
        body_text = raw.decode("utf-8")
    except UnicodeDecodeError:
        body_text = raw.decode("cp1252", errors="replace")

    # An empty body is an empty object
    if not body_text.strip():
        return {}, None

    # It has to be a JSON object
    try:
        payload = json.loads(body_text)
    except ValueError as error:
        return None, (jsonify(error=f"the body isn't valid JSON: {error}"), 400)

    # Lists, numbers and strings aren't accepted
    if not isinstance(payload, dict):
        return None, (jsonify(error="send a JSON object, like {\"text\": \"...\"}"), 400)
    return payload, None

# Pull the message text out of a JSON body or form; returns (text, payload, error response or None)
def read_message():
    payload, error = read_body()

    # A body that can't be read gets its own error
    if error:
        return "", payload, error
    text = str(payload.get("text") or "").strip()

    # Refuse empty or very long messages
    if not text:
        return text, payload, (jsonify(error="text is required"), 400)
    elif len(text) > MAX_TEXT_LENGTH:
        return text, payload, (jsonify(error=f"text is longer than {MAX_TEXT_LENGTH} characters"), 400)
    return text, payload, None

# True if the request asked to wait until speaking is done
def wants_wait(payload):
    return payload.get("wait") in (True, "true", "1")

# Read a date and time sent in ("2026-11-17T18:40:00", with or without a time zone) as local time; None if empty.
# Raises ValueError if it isn't a date and time.
def local_moment(text):
    # Empty means none
    if not text:
        return None
    moment = datetime.datetime.fromisoformat(str(text))

    # Times with a zone are turned into this computer's local time
    if moment.tzinfo:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment

# Which briefing the request asked for, "today" or "tomorrow"; None if it's neither
def asked_day(payload):
    day = str(payload.get("day") or "today").lower()
    return day if day in DAYS else None

# The token a request carries in its "Authorization: Bearer ..." header (empty if none)
def bearer_token():
    header = request.headers.get("Authorization", "")
    return header[7:].strip() if header.startswith("Bearer ") else ""

# None if the request may use Datebook's data (it comes from this machine, e.g. the wall display, or carries a paired
# phone's token), otherwise the error response to send back
def refuse_unpaired():
    # Local pages need no token
    if request.remote_addr in LOCAL_ADDRESSES or datebook.check_token(bearer_token()):
        return None
    return jsonify(error="pair with Nestor first: python -m nestor --pair"), 401

# Build the Flask app around the announcer and the settings
def create_app(announcer, settings):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
    logging.getLogger("werkzeug").setLevel(logging.WARNING)  # Hide a log line for every audio request
    # Spotify sends the browser back here after signing in (Spotify only allows 127.0.0.1, not localhost)
    spotify_redirect = f"http://127.0.0.1:{int(settings.get('port', 8765))}/spotify/callback"
    connector_tools = []  # The connector's copy of John's tools, made on first use
    mood_chats = []  # Datebook's mood chat, made on first use
    secrets = load_secrets()
    has_rail = secrets.get("NJT_USERNAME") and secrets.get("NJT_PASSWORD")

    # The demo's made-up trains need no account
    if settings.get("demo"):
        from nestor.demo.routes import routes
        app.register_blueprint(routes)
        wall = Wall(settings, RailData())
    else:
        wall = Wall(settings, RailData(secrets["NJT_USERNAME"], secrets["NJT_PASSWORD"]) if has_rail else None)
    announcer.listeners.append(wall_live.poke)  # the wall's live feed hears at once when words start or stop playing
    card_types.wall_source = wall  # the Trains and Trip cards use the wall's own trains and plans

    repair.parts.update(announcer=announcer, settings=settings, wall=wall, rail=wall.rail,
                        connector_tools=connector_tools)  # What Claude's repair tools may look at and restart

    # Serve generated audio (speech and chime) to the speaker
    @app.get("/media/<path:file_name>")
    def media(file_name):
        return send_from_directory(CACHE_DIR, file_name)

    # Speak a message straight away: JSON {"text": "...", "wait": false} or a form field "text"
    @app.post("/speak")
    def speak():
        text, payload, error = read_message()

        # Bad requests get their error back
        if error:
            return error
        done = announcer.say(text, hold_for_talk=True)

        # Optionally hold the reply until the message has been spoken
        if wants_wait(payload):
            done.wait(WAIT_TIMEOUT_SECONDS)
        return jsonify(queued=True)

    # Speak an alert from another program: {"text": "...", "source": "datebook", "expires": "2026-11-17T18:40:00",
    # "key": "..."}. Held during quiet hours; dropped once it expires; a repeated key is spoken only once.
    @app.post("/alert")
    def alert():
        text, payload, error = read_message()

        # Bad requests get their error back
        if error:
            return error
        source = str(payload.get("source") or "other")

        # The expiry must be a date and time
        try:
            expires = local_moment(payload.get("expires"))
        except ValueError:
            return jsonify(error="expires must be a date and time like 2026-11-17T18:40:00"), 400

        # Datebook sends its notifications as they look on the phone, so make them read well aloud
        if source == "datebook":
            text = speakable(text)
        status = announcer.alert(text, source=source, key=str(payload.get("key") or "") or None,
                                 expires=expires.isoformat(timespec="seconds") if expires else None)
        return jsonify(queued=status in ("spoken", "held"), held=status == "held", status=status)

    # Recent alerts, newest first (?limit=20)
    @app.get("/alerts")
    def alerts():
        limit = request.args.get("limit", default=20, type=int)
        return jsonify(alerts=list(reversed(read_history()))[:max(0, limit)])

    # All reminders: one-off, repeating, and today's
    @app.get("/reminders")
    def list_reminders():
        return jsonify(reminders.reminders_data())

    # Add a one-off reminder: {"text": "...", "at": "2026-11-15T18:00:00"} or {"text": "...", "when": "tomorrow 6pm"}
    @app.post("/reminders")
    def add_reminder():
        text, payload, error = read_message()

        # Bad requests get their error back
        if error:
            return error

        # An exact time, or words to work one out from
        try:
            moment = datetime.datetime.fromisoformat(payload["at"]) if payload.get("at") else None
        except ValueError:
            return jsonify(error="at must be a date and time like 2026-11-15T18:00:00"), 400

        # Fall back to the words in "when"
        if moment is None:
            moment = parse_when(str(payload.get("when") or ""))

        # The time must be readable and still ahead
        if moment is None or moment <= datetime.datetime.now():
            return jsonify(error="a future time is required, in 'at' or 'when'"), 400
        reminder = reminders.add_reminder(text, moment)
        quiet = QuietHours(settings.get("quiet_hours", "")).is_quiet(moment)
        return jsonify(reminder=reminder, spoken_time=spoken_moment(moment), during_quiet_hours=quiet), 201

    # Delete a one-off reminder by its id
    @app.delete("/reminders/<reminder_id>")
    def delete_reminder(reminder_id):
        # Unknown ids get a 404
        if not reminders.delete_reminder(reminder_id):
            return jsonify(error="no reminder with that id"), 404
        return jsonify(deleted=True)

    # The briefing as data and text, without speaking it (?day=tomorrow for the goodnight preview)
    @app.get("/briefing")
    def show_briefing():
        day = asked_day(request.args)

        # Only today and tomorrow have briefings
        if not day:
            return jsonify(error="day must be today or tomorrow"), 400
        return jsonify(build_briefing(settings, day=day))

    # Speak the briefing now ({"day": "tomorrow"} for the preview, {"wait": true} to reply after it has been spoken)
    @app.post("/briefing")
    def speak_briefing():
        payload, error = read_body()

        # A body that can't be read gets its error back
        if error:
            return error
        day = asked_day(payload)

        # Only today and tomorrow have briefings
        if not day:
            return jsonify(error="day must be today or tomorrow"), 400
        briefing = build_briefing(settings, day=day)
        done = announcer.say(briefing["text"], hold_for_talk=True)

        # Optionally hold the reply until the briefing has been spoken
        if wants_wait(payload):
            done.wait(WAIT_TIMEOUT_SECONDS)
        return jsonify(briefing)

    # "Start my day": end the sleeping period, speak the day ahead, then what was held overnight
    @app.post("/start-my-day")
    def start_day():
        return jsonify(routines.start_my_day(announcer, settings))

    # "Goodnight": speak tomorrow's preview, then start the sleeping period until quiet hours would end
    @app.post("/goodnight")
    def good_night():
        return jsonify(routines.goodnight(announcer, settings))

    # The study session: how it's going, as John hears it (for Datebook and the connector)
    @app.get("/study")
    def study_status():
        return jsonify(study.status())

    # The timers and alarms set, and what's ringing
    @app.get("/timers")
    def list_timers():
        return jsonify(timers.timers_data())

    # Stop or snooze what's ringing
    @app.post("/timers/<what>")
    def stop_timer(what):
        # Only these two, and only in the full service
        if what not in ("stop", "snooze") or not timers.scheduler:
            return jsonify(error="POST /timers/stop or /timers/snooze, while Nestor is running"), 404
        done = timers.scheduler.stop() if what == "stop" else timers.scheduler.snooze()
        return jsonify(done=done)

    # Cancel a timer or alarm by its id
    @app.delete("/timers/<item_id>")
    def delete_timer(item_id):
        # Unknown ids get a 404
        if not timers.cancel(item_id):
            return jsonify(error="no timer or alarm with that id"), 404
        return jsonify(deleted=True)

    # What's playing on Spotify, for the wall screen: {"playing", "track", "artists", "album", "art", "progress_ms",
    # "duration_ms", "device", "signed_in"}
    @app.get("/music")
    def now_playing():
        # Without Spotify set up there's nothing playing to show
        if spotify.music:
            state = dict(spotify.music.now, signed_in=spotify.music.signed_in())
        else:
            state = dict(spotify.describe_player(None), signed_in=False)
        return refuse_unpaired() or jsonify(state)  # Only this machine (the wall screen) and a paired phone may look

    # What the wall strip shows right now, for the wall's gaming screen to copy (it only reads, never changes the
    # lights): {"on", "brightness", "colors" (one "#rrggbb" per segment), "animating"}; {"found": false} without one
    @app.get("/lights/strip")
    def strip_look():
        look = govee.lights.strip_look() if govee.lights else None
        return refuse_unpaired() or jsonify(look if look else {"found": False})

    # Sign Nestor in to Spotify: open http://127.0.0.1:8765/spotify/login in a browser on this PC
    @app.get("/spotify/login")
    def spotify_login():
        # Only from this PC, and only once Spotify is set up in .env
        if request.remote_addr not in LOCAL_ADDRESSES:
            return jsonify(error="sign in from the PC Nestor runs on"), 403
        elif not spotify.music:
            return jsonify(error="put SPOTIFY_CLIENT_ID in .env and restart Nestor first"), 503
        return redirect(spotify.music.login_url(spotify_redirect))

    # Where Spotify comes back to with the sign-in code
    @app.get("/spotify/callback")
    def spotify_callback():
        # Spotify sends an error instead when the sign-in was cancelled
        if request.args.get("error") or not spotify.music:
            return f"Spotify sign-in didn't finish: {request.args.get('error') or 'Spotify is not set up'}", 400

        # A bad or old code is explained
        try:
            spotify.music.finish_login(request.args.get("code", ""), request.args.get("state", ""), spotify_redirect)
        except spotify.SpotifyError as error:
            return f"Spotify sign-in didn't finish: {error}", 400
        return "Nestor is signed in to Spotify. You can close this tab."

    # The tools Claude Code and Claude Desktop get through the connector (nestor_connector.py): John's, without his
    # memory, plus speaking and the home's status
    @app.get("/tools")
    def list_tools():
        return refuse_unpaired() or jsonify(tools=connector_tool_definitions())

    # Run one of those tools: the body is its input; answers {"result": "..."} or an error with the reason
    @app.post("/tools/<name>")
    def run_tool(name):
        payload, error = read_body()
        refused = refuse_unpaired()

        # Only this PC or a paired computer, a readable body, and a tool the connector has
        if refused or error:
            return refused or error
        elif name not in {tool["name"] for tool in connector_tool_definitions()}:
            return jsonify(error=f"no tool called {name}"), 404

        # The tools are made on first use, and again after a restart of the trains (John's own copy lives in his
        # brain)
        if not connector_tools:
            connector_tools.append(JohnTools(announcer, settings, RailData(load_secrets().get("NJT_USERNAME"),
                                                                           load_secrets().get("NJT_PASSWORD"))))

        # A failing tool sends back what went wrong
        try:
            return jsonify(result=connector_tools[0].call(name, payload))
        except Exception as tool_error:
            log.info("Claude's %s failed: %s", name, tool_error)
            return jsonify(error=str(tool_error)), 400

    # Datebook's mood chat: {"chat": "" for a new one, "text", "lights": "wall", "showing": the designer's look}; answers
    # {"chat", "reply", "choices", "done", "look"}
    @app.post("/moods/chat")
    def mood_chat():
        payload, error = read_body()
        refused = refuse_unpaired()

        # Only paired phones (or this machine), with a readable body
        if refused or error:
            return refused or error
        elif not load_secrets().get("ANTHROPIC_API_KEY"):
            return jsonify(error="Nestor has no Claude key, so the mood chat is off"), 503

        # The chat is made on first use
        if not mood_chats:
            mood_chats.append(MoodChat(announcer, settings, load_secrets()["ANTHROPIC_API_KEY"]))

        # A bad message or a failed call sends back what went wrong
        try:
            return jsonify(mood_chats[0].say(payload.get("chat", ""), payload.get("text", ""),
                                             payload.get("lights", ""), payload.get("showing")))
        except ValueError as chat_error:
            return jsonify(error=str(chat_error)), 400
        except Exception as chat_error:
            log.info("The mood chat failed: %s", chat_error)
            return jsonify(error="The mood chat couldn't answer just now"), 502

    # Quick check that Nestor is running, which speaker it uses and since when (a restart shows as a new time)
    @app.get("/health")
    def running():
        return jsonify(status="ok", speaker=announcer.speaker.name,
                       started=health.started.isoformat(timespec="seconds"))

    # The wall display's page on the 7-inch screen
    @app.get("/screen")
    def screen():
        return send_from_directory(WALL_DIR, "index.html")

    # The wall display's scripts, pictures and fonts (only fonts are kept by the browser without asking; for the rest
    # it asks whether its copy is still right, so a changed script or picture shows as soon as the page reloads)
    @app.get("/screen/<path:file_name>")
    def screen_file(file_name):
        keep = file_name.startswith("fonts/")
        return send_from_directory(WALL_DIR, file_name, max_age=3600 if keep else 0)

    # Everything the wall display shows right now: weather, the next event, Later today, trains, music, men's foil
    @app.get("/wall/state")
    def wall_state():
        return refuse_unpaired() or jsonify(wall.state())

    # What the wall shows right now (it sends this whenever it changes), so John can see it
    @app.post("/wall/screen")
    def wall_screen_report():
        refused = refuse_unpaired()

        # Only this machine (the wall) and paired devices may report
        if refused:
            return refused
        body, error = read_body()

        # A body that isn't a JSON object is refused
        if error:
            return error
        wall_live.report(dict(body))
        return jsonify(ok=True)

    # A tap on the wall that changes Nestor's side: "flip" turns the Trains screen around (its title's ⇄), "flip_on"
    # opens it the way back (the rail card's ⇄); answers {"flipped"}
    @app.post("/wall/act")
    def wall_act():
        refused = refuse_unpaired()

        # Only this machine (the wall) and paired devices may act
        if refused:
            return refused
        body, error = read_body()
        action = body.get("action") if not error else ""

        # Flip, flip on, cross a thing off (or back on) the lists, a card's buttons, the Study timer card's Close, or
        # the card types' taps; anything else is refused
        if action == "study_close" and study.wall_state():
            return jsonify(study.change_session(card="close"))
        elif str(action).startswith("type_"):
            return card_type_tap(action, body)
        elif action in ("card_fav", "card_seen", "card_timer", "card_delete") and body.get("id"):
            return jsonify(card_button(action, body["id"], body.get("button", "")))
        elif action == "cross" and body.get("id") not in (None, ""):
            crossed = bool(body.get("crossed"))
            done = (datebook.bring_back if crossed else datebook.cross_off)(body["id"], body.get("kind") or None)
            card_types.refresh("list")  # the List card shows it crossed off at once
            return jsonify(done)
        elif action == "flip":
            wall_live.set_tweaks(flipped=not wall_live.tweaks()["flipped"], station="", station_until="")
        elif action == "flip_on":
            wall_live.set_tweaks(flipped=True, station="", station_until="")
        else:
            return error or (jsonify(error="action must be flip or flip_on"), 400)
        return jsonify(flipped=wall_live.tweaks()["flipped"])

    # Datebook's Show on wall: a plan's card ({"title", "start", "place"}) goes up on the wall; answers {"shown"}
    @app.post("/wall/plan-card")
    def wall_plan_card():
        refused = refuse_unpaired()

        # Only paired phones (and this machine) may put cards up
        if refused:
            return refused
        body, error = read_body()

        # A plan without its title is refused; it fills the Trip card
        try:
            title = str(body.get("title") or "").strip() if not error else ""

            # Only a plan with its title
            if not error and not title:
                raise ValueError("a plan's card needs its title")
            shown = card_types.request("trip", {"plan": title}, by="tap") if not error else None
        except ValueError as problem:
            return jsonify(error=str(problem)), 400
        return error or jsonify(shown=shown["made"])

    # Datebook's Show on wall for a whole trip ({"id": its first plan's id}): the trip's card opens on the wall; answers
    # {"shown"} (the trip's name)
    @app.post("/wall/trip-card")
    def wall_trip_card():
        refused = refuse_unpaired()

        # Only paired phones (and this machine) may open it
        if refused:
            return refused
        body, error = read_body()

        # A bad body says so
        if error:
            return error
        wanted = str(body.get("id") or "").strip()
        trips = (datebook.read_state().get("lists") or {}).get("trips") or []
        trip = next((item for item in trips if isinstance(item, dict) and str(item.get("id") or "") == wanted), None)

        # Only a trip Datebook has sent
        if not trip:
            return jsonify(error=f"no trip {wanted!r} in Datebook's lists"), 404
        wall_live.show("tripcard", {"id": wanted})
        return jsonify(shown=trip.get("title") or "")

    # A tap on a card type: its tile in the card section ("type_tile"), a choice or quick pick on the asking screen
    # ("type_answer", "type_pick"), its Cancel ("type_cancel"), a card's Close, ★ Save or a timer's Stop
    # ("type_close", "type_save", "type_stop"), or renaming or deleting a quick pick ("type_pick_rename",
    # "type_pick_delete"); bad ones answer 400
    def card_type_tap(action, body):
        kind = str(body.get("type") or "")

        # A tap that can't be done says why
        try:
            # Each tap its own way
            if action == "type_tile":
                done = card_types.tile(kind)
            elif action == "type_answer":
                done = card_types.answer_tap(str(body.get("value") or ""))
            elif action == "type_pick":
                done = card_types.use_pick(str(body.get("id") or ""))
            elif action == "type_cancel":
                done = card_types.cancel_asking()
            elif action == "type_close":
                done = card_types.close(kind)
            elif action == "type_save":
                done = card_types.save_pick(kind, str(body.get("name") or ""))
            elif action == "type_stop":
                done = card_types.stop_item(str(body.get("id") or ""))
            elif action in ("type_pick_rename", "type_pick_delete"):
                done = card_types.change_pick(str(body.get("id") or ""), action.split("_")[-1],
                                              str(body.get("name") or ""))
            else:
                raise ValueError(f"there's no {action} tap")
        except ValueError as problem:
            return jsonify(error=str(problem)), 400
        return jsonify(done)

    # John says a line of his office's on the speaker, without the chime (nothing in the sleeping period, and only
    # once you've finished talking to him); returns what he said ("" for nothing)
    def john_says(line):
        # Nothing to say, or everyone's asleep
        if not line or announcer.quiet_hours.is_quiet():
            return ""
        announcer.say(line, with_chime=False, hold_for_talk=True)
        return line

    # What a Claude Code session is doing, from its hook on the PC (or the office's test page): {"session": "...",
    # "project": "Nestor", "state": "working", "needs", "done" or "gone", "question": "...", "min_seconds": 60}; John
    # says the news out loud (Claude just started needing you, or just finished a turn of at least min_seconds, when
    # that's given); answers the office's state
    @app.post("/office/session")
    def office_session():
        body, error = read_body()

        # A body that can't be read gets its error back
        if error:
            return error

        # An unknown state, a missing session id or a shortest turn that isn't a number is explained
        try:
            shortest = body.get("min_seconds")
            news = office.set_session(body.get("session"), body.get("project"), str(body.get("state") or ""),
                                      body.get("question"), None if shortest is None else float(shortest))
        except (TypeError, ValueError) as problem:
            return jsonify(error=str(problem)), 400
        john_says(news)
        return jsonify(office.office_state())

    # The office's record player: pause the music if it's playing, otherwise carry on where Spotify left off; answers
    # {"music": "playing" or "paused"}, or an error with the reason
    def record_tap():
        # Spotify needs setting up first
        if not spotify.music or not spotify.music.signed_in():
            return jsonify(error="Spotify isn't set up yet"), 503

        # Spotify's refusal is passed on in plain words
        try:
            playing = spotify.music.is_playing()
            spotify.music.control("pause" if playing else "resume")
        except spotify.SpotifyError as problem:
            return jsonify(error=str(problem)), 502
        return jsonify(music="paused" if playing else "playing")

    # A tap in the office: {"what": "john", "tab", "phone", "lamp" or "radio", "session": "..."}, which John answers
    # out loud; answers {"said": "..."} ("" when he stays quiet). He reads Claude's question even while the speaker is
    # busy; his other lines wait for quiet, so quick taps don't pile up. {"what": "record"} plays or pauses Spotify
    # instead and answers {"music": "playing" or "paused"}.
    @app.post("/office/tap")
    def office_tap():
        body, error = read_body()
        refused = refuse_unpaired()

        # Only this machine (the wall) and paired devices, with a body that can be read
        if refused or error:
            return refused or error
        what = str(body.get("what") or "")
        session_id = str(body.get("session") or "")

        # The record player works the music; nothing is said
        if what == "record":
            return record_tap()
        asked = what == "phone" and bool(session_id)
        line = office.tap_line(what, session_id) if asked or not announcer.busy() else ""
        return jsonify(said=john_says(line))

    # The office's test page: {"do": "open"} or "close" (the office on the wall), "pose" with {"pose": "feet"} (forces
    # John's pose; "" lets the office choose again) or "clear" (empties the office); answers the office's state
    @app.post("/office/test")
    def office_test():
        body, error = read_body()
        action = body.get("do") if not error else ""

        # Each thing the page can ask for; anything else is refused
        try:
            if action in ("open", "close"):
                wall_live.show("office" if action == "open" else "close")
            elif action == "pose":
                office.force_pose(str(body.get("pose") or ""))
            elif action == "clear":
                office.clear()
            else:
                return error or (jsonify(error="do must be open, close, pose or clear"), 400)
        except ValueError as problem:
            return jsonify(error=str(problem)), 400
        return jsonify(office.office_state())

    # The GIFs the gaming screen's monitors play, from data/gaming-clips/ (copied there, never committed): {"clips":
    # [file names]}
    @app.get("/gaming/clips")
    def gaming_clips():
        found = sorted(name for name in os.listdir(GAMING_CLIPS_DIR)
                       if name.lower().endswith(CLIP_TYPES)) if os.path.isdir(GAMING_CLIPS_DIR) else []
        return refuse_unpaired() or jsonify(clips=found)

    # One of the gaming screen's GIFs
    @app.get("/gaming/clips/<path:file_name>")
    def gaming_clip(file_name):
        return refuse_unpaired() or send_from_directory(GAMING_CLIPS_DIR, file_name, max_age=86400)

    # A picture downloaded for a card (only this machine, the wall, and paired devices)
    @app.get("/wall/card-image/<path:file_name>")
    def card_image(file_name):
        return refuse_unpaired() or send_from_directory(wall_cards.IMAGES_DIR, file_name, max_age=86400)

    # A card's button on the wall: Favourite (on or off), a tile on the Cards screen (shows it, as John would), Delete
    # after holding a tile (not favourites: they're unfavourited first), or a timer card's Start, Stop or Reset (its
    # real Nestor timer)
    def card_button(action, card_id, button):
        card = wall_cards.find_card(wall_cards.read_store(), card_id)

        # Only cards that exist
        if not card:
            return {"error": "no such card"}
        elif action == "card_delete" and card.get("favourite"):
            return {"error": f"Unfavourite {card['name']} first"}
        elif action == "card_delete":
            wall_cards.change_card(card_id, "delete")
            return {"deleted": card["name"]}
        elif action == "card_fav":
            changed = wall_cards.change_card(card_id, "unfavourite" if card.get("favourite") else "favourite")
            return {"favourite": changed.get("favourite")}
        elif action == "card_seen":
            return {"shown": wall_cards.show_card(card_id)["name"]}
        pieces = [piece for piece in card["pieces"] if piece.get("type") == "timer"]
        label = (pieces[0].get("label") if pieces else "") or card["name"]

        # Stop and Reset end the timer; Start starts it again from its full length
        for item in timers.timers_data()["items"]:
            # Only this card's timer
            if item["kind"] == "timer" and item.get("label", "").lower() == label.lower():
                timers.cancel(item["id"])

        # Start rings again after the card's minutes
        if button == "start" and pieces and pieces[0].get("minutes"):
            timers.add_timer(float(pieces[0]["minutes"]) * 60, label)
        return {"timer": button}

    # Whether John's microphone is muted (he can't be woken while it is)
    @app.get("/john/mute")
    def mute_state():
        return refuse_unpaired() or jsonify(muted=mic_mute.muted())

    # Mute or unmute John's microphone: {"muted": true or false}, from the wall's Mic button or the phone; muting
    # also ends a conversation he's in
    @app.post("/john/mute")
    def mute_john():
        from nestor import john  # Imported here only: John's libraries load slowly, and only the full service has him
        refused = refuse_unpaired()
        body, problem = read_body()

        # Only this machine (the wall) and paired devices, with a yes or no
        if refused or problem:
            return refused or problem
        elif not isinstance(body.get("muted"), bool):
            return jsonify(error='send {"muted": true} or {"muted": false}'), 400
        by = "the wall" if request.remote_addr in LOCAL_ADDRESSES else "the phone"
        muted = mic_mute.set_muted(body["muted"], by)

        # He stops at once when muted mid-conversation
        if muted and john.current:
            john.current.cancel()
        return jsonify(muted=muted)

    # Stop John (a tap anywhere on the wall): a conversation ends, or else whatever he's saying on his own (an alert,
    # Claude's news, the briefing) stops and is dropped. A ringing alarm keeps its own Stop and Snooze. Answers
    # {"stopped"}.
    @app.post("/john/stop")
    def stop_john():
        from nestor import john  # Imported here only: John's libraries load slowly, and only the full service has him
        refused = refuse_unpaired()
        ringing = timers.scheduler and timers.scheduler.ringing

        # Only this machine (the wall) and paired devices may stop him; a conversation first, then anything said
        if refused:
            return refused
        elif john.current and john.current.cancel():
            return jsonify(stopped=True)
        return jsonify(stopped=not ringing and announcer.stop_speaking())

    # The wall's live feed (Server-Sent Events): John's state, what's ringing, the sleeping period, the first alarm and
    # the timers, sent whenever they change
    @app.get("/wall/live")
    def wall_live_feed():
        refused = refuse_unpaired()

        # Only this machine (the wall) and paired devices may watch it
        if refused:
            return refused

        # Send the state at once and again whenever it changes, with a keep-alive comment in quiet spells
        def stream():
            version = -1
            sent = None
            quiet_since = datetime.datetime.now()

            # Runs until the page closes the connection
            while True:
                version = wall_live.wait(version, LIVE_CHECK_SECONDS)
                state = wall_live.live_state(announcer)

                # Something new goes out; otherwise a comment now and then keeps the connection open
                if state != sent:
                    sent = state
                    quiet_since = datetime.datetime.now()
                    yield f"event: live\ndata: {json.dumps(state)}\n\n"
                elif (datetime.datetime.now() - quiet_since).total_seconds() >= HEARTBEAT_SECONDS:
                    quiet_since = datetime.datetime.now()
                    yield ": still here\n\n"
        return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    # Pair a phone: {"code": "123456", "device": "Pixel 9"} with the code from python -m nestor --pair; answers
    # {"token": "..."}, which the phone sends with every Datebook call after that. A computer (the Claude connector)
    # adds "kind": "computer".
    @app.post("/pair")
    def pair():
        payload, error = read_body()

        # A body that can't be read gets its error back
        if error:
            return error
        token, problem = datebook.pair(payload.get("code") or "", payload.get("device") or "",
                                       kind=payload.get("kind") or "phone")

        # A wrong or old code gets the reason back
        if problem:
            return jsonify(error=problem), 403
        return jsonify(token=token), 201

    # Unpair the phone whose token this is
    @app.delete("/pair")
    def unpair():
        # Only a known token can be removed
        if not datebook.unpair(bearer_token()):
            return jsonify(error="that token isn't paired"), 404
        return jsonify(unpaired=True)

    # Datebook's latest snapshot, with "connected", "stale" and "updated"
    @app.get("/datebook/state")
    def datebook_state():
        return refuse_unpaired() or jsonify(datebook.read_state())

    # Datebook sends its whole snapshot (waiting, lists, notes, reminders, trip); it replaces the last one
    @app.put("/datebook/state")
    def save_datebook_state():
        refused = refuse_unpaired()

        # Only paired phones (or this machine) may change it
        if refused:
            return refused
        snapshot, error = read_body()

        # It has to be a JSON object
        if error or not request.is_json:
            return error or (jsonify(error="send the snapshot as a JSON object"), 400)
        datebook.save_state(snapshot)
        return jsonify(saved=True)

    # Datebook sends where Google can reach the phone ({"token": "..."}), so John can ring it away from this Wi-Fi
    @app.put("/datebook/push")
    def save_push_token():
        refused = refuse_unpaired()

        # Only paired phones (or this machine) may change it
        if refused:
            return refused
        payload, error = read_body()

        # A body that can't be read gets its error back
        if error:
            return error

        # An empty token gets the reason back
        try:
            phone_finder.save_push_token(payload.get("token"))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(saved=True)

    # Live feed of Datebook's snapshot for the wall display (Server-Sent Events): the current one straight away,
    # then each new one as it arrives
    @app.get("/datebook/events")
    def datebook_events():
        refused = refuse_unpaired()

        # Only paired phones (or this machine) may watch it
        if refused:
            return refused

        # Send snapshots as they change, and a keep-alive comment when there's nothing new
        def stream():
            version = -1

            # Runs until the page closes the connection
            while True:
                version, state = datebook.next_state(version, HEARTBEAT_SECONDS)

                # A quiet spell gets a comment line, a change the new snapshot
                if state is None:
                    yield ": still here\n\n"
                else:
                    yield f"event: state\ndata: {json.dumps(state)}\n\n"
        return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    # Ask the phone to do something: {"action": "add" | "ignore" | "done", "id": 12} or
    # {"action": "new_plan", "text": "dinner with Sam Friday at 7"}
    @app.post("/datebook/actions")
    def add_datebook_action():
        refused = refuse_unpaired()

        # Only paired phones (or this machine) may queue actions
        if refused:
            return refused
        payload, error = read_body()

        # A body that can't be read gets its error back
        if error:
            return error

        # Bad actions get the reason back
        try:
            queued = datebook.add_action(payload.get("action"), payload.get("id"), payload.get("text"))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(queued=queued), 201

    # The phone collects waiting actions; ?wait=50 holds the request open up to 50 seconds until one arrives
    @app.get("/datebook/actions")
    def take_datebook_actions():
        refused = refuse_unpaired()

        # Only paired phones (or this machine) may take them
        if refused:
            return refused
        return jsonify(actions=datebook.take_actions(request.args.get("wait", default=0, type=float)))
    return app

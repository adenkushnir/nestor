# The demo page's web routes: the page itself, its live feed (chat, John's state, the demo clock and weather), typing to
# John, the hold-to-talk button, the time and weather controls, and album art for the made-up songs
import datetime
import json
import os
from flask import Blueprint
from flask import Response
from flask import jsonify
from flask import request
from flask import send_from_directory
from nestor import datebook
from nestor import wall_live
from nestor.demo import clock
from nestor.demo import fakes
from nestor.demo import state
from nestor.demo import talk
PAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "pages", "demo")
HEARTBEAT_SECONDS = 15
LIVE_CHECK_SECONDS = 1  # John's state changes are noticed this often
LOCAL_ADDRESSES = ("127.0.0.1", "::1")
routes = Blueprint("demo", __name__)

# Only this laptop may use the demo's controls
@routes.before_request
def only_this_laptop():
    # Requests from anywhere else are refused
    if request.remote_addr not in LOCAL_ADDRESSES:
        return jsonify(error="the demo only works on this laptop"), 403

# Everything the page shows that can change
def page_state():
    now = datetime.datetime.now()
    return {"offset_ms": round(clock.offset_seconds() * 1000), "now": now.isoformat(timespec="seconds"),
            "weather": state.weather, "hands_free": state.hands_free, "ears_ready": talk.ears_ready,
            "john": wall_live.john_state, "chat": state.chat}

# The demo page
@routes.get("/demo")
def page():
    return send_from_directory(PAGE_DIR, "index.html", max_age=0)

# The demo page's script and styles
@routes.get("/demo/page/<path:file_name>")
def page_file(file_name):
    return send_from_directory(PAGE_DIR, file_name, max_age=0)

# The page's state right now (the wall's clock script reads this when it loads)
@routes.get("/demo/state")
def get_state():
    return jsonify(page_state())

# Change the demo: {"time": "21:00"}, {"weather": "snow"} and/or {"hands_free": true}
@routes.post("/demo/state")
def set_state():
    payload = request.get_json(silent=True) or {}

    # Each part that was sent; bad values get their reason back
    try:
        # A new time of day on the demo's day
        if payload.get("time"):
            clock.set_time_of_day(str(payload["time"]))
            datebook.last_seen = datetime.datetime.now()  # The pretend phone stays home across the jump
            state.poke()

        # A new weather
        if payload.get("weather"):
            state.set_weather(str(payload["weather"]))

        # Hey John on or off
        if "hands_free" in payload:
            state.set_hands_free(payload["hands_free"])
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(page_state())

# Something typed to John: {"text": "..."}; his answer comes through the live feed
@routes.post("/demo/ask")
def ask():
    text = str((request.get_json(silent=True) or {}).get("text") or "").strip()

    # Empty or very long messages are refused
    if not text or len(text) > 1000:
        return jsonify(error="type up to 1000 characters"), 400
    talk.typed(text)
    return jsonify(asked=text), 202

# The hold-to-talk button: {"down": true} when pressed, {"down": false} when let go
@routes.post("/demo/hold")
def hold():
    # Pressed or let go
    if (request.get_json(silent=True) or {}).get("down"):
        state.holding.set()
        wall_live.set_john("listening")
    else:
        state.holding.clear()

        # Without the microphone ready, nobody will hear it
        if not talk.ears_ready:
            wall_live.set_john("idle")
            state.add("note", "John's ears are still loading. Type for now.")
    return jsonify(holding=state.holding.is_set(), ears_ready=talk.ears_ready)

# The page's live feed (Server-Sent Events): the state whenever it changes, and a keep-alive now and then
@routes.get("/demo/events")
def events():
    # Send the state at once and again whenever it changes
    def stream():
        version = -1
        sent = None
        quiet = 0.0

        # Runs until the page closes the connection
        while True:
            version = state.wait(version, LIVE_CHECK_SECONDS)
            now_state = page_state()
            compare = dict(now_state, offset_ms=round(now_state["offset_ms"] / 2000), now="")

            # Something new goes out; otherwise a comment now and then keeps the connection open
            if compare != sent:
                sent = compare
                quiet = 0.0
                yield f"event: demo\ndata: {json.dumps(now_state)}\n\n"
            else:
                quiet += LIVE_CHECK_SECONDS

                # A keep-alive in quiet spells
                if quiet >= HEARTBEAT_SECONDS:
                    quiet = 0.0
                    yield ": still here\n\n"
    return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

# Album art for a made-up song
@routes.get("/demo/art/<int:index>.svg")
def art(index):
    return Response(fakes.album_art(index), mimetype="image/svg+xml")

# Study sessions: focus and break blocks between a start and an end, kept in data/study_session.json. The current
# block is worked out from the clock, so a session survives a restart and runs past midnight. An end that lands in a
# break moves back to the close of the last focus block; one that lands in a focus block cuts that block short. At
# each switch the speaker rings (through the timers' ringing, so "stop" works the same) and says what's next; the wall
# shows the full-screen Study timer card from the live feed, until 10 minutes after the session ends.
import datetime
import logging
import math
import os
import threading
import time
import uuid
from nestor import health
from nestor import timers
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
from nestor.when import parse_clock
STUDY_PATH = os.path.join(DATA_DIR, "study_session.json")
USUAL = {"focus": 45, "break": 15}  # "The usual" before there has been a session
LONGEST_MINUTES = 240  # The longest focus or break block
PAST_START = datetime.timedelta(minutes=30)  # "Start at 3" said at 3:10 means 3:00 today, not tomorrow
FINISHED_SHOWN = datetime.timedelta(minutes=10)  # The "That's it" card stays this long after the end
LATE_LIMIT = datetime.timedelta(minutes=10)  # Switches missed by more than this (Nestor was off) don't ring
CHECK_SECONDS = 1
HOUR_WORDS = ("twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven")
QUESTIONS = {"focus": "How long do you want to focus for?", "break": "And how long for breaks?",
             "start": "When do you want to start?", "end": "And when do you want to finish?"}
state_lock = threading.Lock()
listeners = []  # Called whenever the session changes (the wall's live feed)
scheduler = None  # The running StudyScheduler
log = logging.getLogger(__name__)

# Everything saved: {"session": {...} or None, "last_lengths": {"focus", "break"}, "checked": ISO time}
def read_state():
    return read_json(STUDY_PATH, {})

# Save it, and tell the listeners
def write_state(state):
    write_json(STUDY_PATH, state)

    # Each listener, once
    for listener in listeners:
        listener()

# A time to read back, 12-hour without AM/PM: "3", "8:45"
def short_clock(moment):
    hour = moment.hour % 12 or 12
    return str(hour) if moment.minute == 0 else f"{hour}:{moment.minute:02d}"

# A time on the wall card: spelled out on the hour ("five"), numbers otherwise ("5:15")
def card_clock(moment):
    # On the hour it's a word
    if moment.minute == 0:
        return HOUR_WORDS[moment.hour % 12]
    return short_clock(moment)

# Minutes in words: "1 minute", "24 minutes"
def minute_words(minutes):
    return "1 minute" if minutes == 1 else f"{minutes} minutes"

# A block's length in whole minutes
def block_minutes(block):
    return round((block["end"] - block["start"]).total_seconds() / 60)

# Where a session really ends, and why it moved: an end in a break moves back to the close of the last focus block
# ("break"), an end in a focus block cuts it short ("cut"), an end between them stays ("")
def trimmed_end(start, asked_end, focus, rest):
    cycle = datetime.timedelta(minutes=focus + rest)
    whole = (asked_end - start) // cycle
    left = (asked_end - start) - whole * cycle
    focus_length = datetime.timedelta(minutes=focus)

    # Exactly at a break's end means the last thing would be a break; inside a focus block cuts it; at a focus
    # block's end is just right; anything else is in a break
    if left == datetime.timedelta(0):
        return start + (whole - 1) * cycle + focus_length, "break"
    elif left < focus_length:
        return asked_end, "cut"
    elif left == focus_length:
        return asked_end, ""
    return start + whole * cycle + focus_length, "break"

# What comes after a block, for the card and John: "then you're done", "then a 15 minute break", "then 45 minutes
# of focus"
def then_words(session_blocks, index):
    after = session_blocks[index + 1] if index + 1 < len(session_blocks) else None

    # The end, a break, or more focus
    if after is None:
        return "then you're done"
    elif after["kind"] == "break":
        return f"then a {block_minutes(after)} minute break"
    return f"then {minute_words(block_minutes(after))} of focus"

# A session's blocks in order: [{"kind": "focus" or "break", "start", "end"}] as datetimes, up to its end
def blocks(session, until=None):
    start = datetime.datetime.fromisoformat(session["start"])
    end = until or datetime.datetime.fromisoformat(session["end"])
    lengths = {"focus": datetime.timedelta(minutes=session["focus"]),
               "break": datetime.timedelta(minutes=session["break"])}
    found = []
    kind = "focus"

    # Focus, break, focus... until the end, the last one cut where the end falls
    while start < end:
        found.append({"kind": kind, "start": start, "end": min(start + lengths[kind], end)})
        start += lengths[kind]
        kind = "break" if kind == "focus" else "focus"
    return found

# The session as planned (before any early end), which counts the blocks
def planned_blocks(session):
    return blocks(session, datetime.datetime.fromisoformat(session.get("planned_end") or session["end"]))

# How many focus blocks are done by now, and how many the session has
def focus_count(session, now):
    focus_blocks = [block for block in planned_blocks(session) if block["kind"] == "focus"]
    return len([block for block in focus_blocks if block["end"] <= now]), len(focus_blocks)

# The session saved, or None
def saved_session():
    return read_state().get("session")

# Return True while a session is still to come or going (not finished)
def is_running(session, now):
    return bool(session) and now < datetime.datetime.fromisoformat(session["end"])

# Where the session is now: {"state": "before", "focus", "break", "finished" or "over", "block" (the block now, for
# focus and break), "index", "last" (True in the last block)}
def where(session, now):
    start = datetime.datetime.fromisoformat(session["start"])
    end = datetime.datetime.fromisoformat(session["end"])

    # Before, after, or in one of the blocks
    if now < start:
        return {"state": "before"}
    elif now >= end + FINISHED_SHOWN:
        return {"state": "over"}
    elif now >= end:
        return {"state": "finished"}
    session_blocks = blocks(session)

    # The block that holds now
    for index, block in enumerate(session_blocks):
        # Found it
        if block["start"] <= now < block["end"]:
            return {"state": block["kind"], "block": block, "index": index, "last": index == len(session_blocks) - 1}
    return {"state": "finished"}

# Read a start: "now" (from this minute), a time like 15:00 (today, or tomorrow when it passed more than half an hour
# ago) or an ISO date and time
def read_start(text, now):
    text = str(text).strip().lower()

    # Now, a full date and time, or a time of day
    if text in ("now", "right now"):
        return now.replace(second=0, microsecond=0)
    elif "t" in text and "-" in text:
        return datetime.datetime.fromisoformat(text)
    clock = parse_clock(text)

    # A time must be readable
    if clock is None:
        raise ValueError(f"couldn't read the start {text!r}; use now or a time like 15:00")
    moment = datetime.datetime.combine(now.date(), clock)

    # Long gone today means tomorrow
    if moment < now - PAST_START:
        moment += datetime.timedelta(days=1)
    return moment

# Read an end: a time like 21:00 (the first time it comes round after the start, so past midnight works) or an ISO
# date and time
def read_end(text, start):
    text = str(text).strip().lower()

    # A full date and time is taken as it is
    if "t" in text and "-" in text:
        moment = datetime.datetime.fromisoformat(text)

        # It has to be after the start
        if moment <= start:
            raise ValueError("the end has to be after the start")
        return moment
    clock = parse_clock(text)

    # A time must be readable
    if clock is None:
        raise ValueError(f"couldn't read the end {text!r}; use a time like 21:00")
    moment = datetime.datetime.combine(start.date(), clock)

    # The first time it comes round after the start
    if moment <= start:
        moment += datetime.timedelta(days=1)
    return moment

# Read a block length in minutes: a number, "usual" (the last session's), or "" (not said yet: None)
def read_length(text, kind, last):
    text = str(text).strip().lower()

    # Not said, the usual, or a number of minutes
    if not text:
        return None
    elif "usual" in text:
        return int(last[kind])

    # It must be a number
    try:
        minutes = round(float(text.split()[0]))
    except ValueError:
        raise ValueError(f"couldn't read the {kind} length {text!r}; use minutes, like 45")

    # Within sense
    if not 1 <= minutes <= LONGEST_MINUTES:
        raise ValueError(f"the {kind} length has to be 1 to {LONGEST_MINUTES} minutes")
    return minutes

# What a moved end says: "That lands in a break, so you finish at 8:45." / "That cuts the last focus block to 20
# minutes."
def moved_words(why, session):
    # Nothing moved, an end in a break, or a cut focus block
    if not why:
        return ""
    elif why == "break":
        end = datetime.datetime.fromisoformat(session["end"])
        return f"That lands in a break, so you finish at {short_clock(end)}."
    return f"That cuts the last focus block to {minute_words(block_minutes(blocks(session)[-1]))}."

# The line John reads back: "45 on, 15 off, 3 to 9. You're on."
def read_back(session):
    start = datetime.datetime.fromisoformat(session["start"])
    end = datetime.datetime.fromisoformat(session["end"])
    return f"{session['focus']} on, {session['break']} off, {short_clock(start)} to {short_clock(end)}. You're on."

# Stop the ringing if it's this study session's switch that's ringing
def stop_study_ring():
    ringing = timers.scheduler.ringing if timers.scheduler else None

    # Only a study ring
    if ringing and ringing.get("kind") == "study":
        timers.scheduler.stop()

# Start a session from what was said (empty for what wasn't; "usual" for the usual lengths). Something missing gets
# the one question to ask next; a running session gets asked about unless replace is set. Returns what John needs.
def start_session(focus="", rest="", start="", end="", replace=False, now=None):
    now = now or datetime.datetime.now()
    state = read_state()
    last = state.get("last_lengths") or USUAL
    known = {"focus": read_length(focus, "focus", last), "break": read_length(rest, "break", last),
             "start": read_start(start, now) if str(start).strip() else None}
    known["end"] = read_end(end, known["start"] or now) if str(end).strip() else None
    running = state.get("session")

    # A session on now is replaced only when the user said yes
    if is_running(running, now) and not replace:
        return {"running": status(now), "ask": f"You've got a session on until "
                f"{short_clock(datetime.datetime.fromisoformat(running['end']))}. Replace it?"}
    missing = [part for part in ("focus", "break", "start", "end") if known[part] is None]

    # One short question at a time, for the first thing not said
    if missing:
        heard = {part: (value.isoformat(timespec="minutes") if isinstance(value, datetime.datetime) else value)
                 for part, value in known.items() if value is not None}
        return {"missing": missing, "ask": QUESTIONS[missing[0]], "heard": heard}
    session_end, why = trimmed_end(known["start"], known["end"], known["focus"], known["break"])
    session = {"id": uuid.uuid4().hex[:6], "focus": known["focus"], "break": known["break"],
               "start": known["start"].isoformat(timespec="seconds"),
               "end": session_end.isoformat(timespec="seconds"),
               "planned_end": session_end.isoformat(timespec="seconds"),
               "asked_end": known["end"].isoformat(timespec="seconds"), "made": now.isoformat(timespec="seconds"),
               "ring_start": known["start"] > now, "ended_early": False, "card_closed": False}
    # One change to the file at a time
    with state_lock:
        state = read_state()
        state.update(session=session, last_lengths={"focus": known["focus"], "break": known["break"]},
                     checked=now.isoformat(timespec="seconds"))
        write_state(state)

    # A ring from the session it replaced stops
    if running:
        stop_study_ring()
    return {"started": status(now), "note": moved_words(why, session), "read_back": read_back(session)}

# How the session is going, for John and the API ("how long is left")
def status(now=None):
    now = now or datetime.datetime.now()
    state = read_state()
    session = state.get("session")
    last = state.get("last_lengths") or USUAL

    # No session, or one long over
    if not session or where(session, now)["state"] == "over":
        return {"running": False, "usual_lengths": last}
    place = where(session, now)
    start = datetime.datetime.fromisoformat(session["start"])
    end = datetime.datetime.fromisoformat(session["end"])
    done, total = focus_count(session, now)
    found = {"running": place["state"] != "finished", "state": place["state"], "focus": session["focus"],
             "break": session["break"], "start": session["start"], "end": session["end"], "blocks_done": done,
             "blocks": total, "card_open": not session.get("card_closed"), "usual_lengths": last}

    # Said in words: what's left of the block now and what comes next
    if place["state"] == "before":
        found["said"] = f"Starts at {short_clock(start)}, {session['focus']} on, {session['break']} off, until " \
                        f"{short_clock(end)}."
    elif place["state"] == "finished":
        found["said"] = f"The session's done: {done} of {total} blocks."
    else:
        left = math.ceil((place["block"]["end"] - now).total_seconds() / 60)
        what = "focus" if place["state"] == "focus" else "the break"
        found["said"] = f"{minute_words(left)} left of {what}, {then_words(blocks(session), place['index'])}" + \
            ("." if place["last"] else f". The session ends at {short_clock(end)}.")
    return found

# Change the running session: a new end (trimmed the same way), or the wall card shown again ("show") or closed
# ("close"). Returns the status, with what moved.
def change_session(end="", card="", now=None):
    now = now or datetime.datetime.now()
    note = ""
    # One change to the file at a time
    with state_lock:
        state = read_state()
        session = state.get("session")

        # Only a session that isn't over can change
        if not session or where(session, now)["state"] == "over":
            raise ValueError("there's no study session on")

        # A new end, from the same start
        if str(end).strip():
            # A finished session can't be stretched again
            if not is_running(session, now):
                raise ValueError("the session's already done; start a new one")
            start = datetime.datetime.fromisoformat(session["start"])
            asked = read_end(end, start)

            # An end already gone isn't a change: that's ending it
            if asked <= now:
                raise ValueError("that time's already passed; to stop now, end the session")
            session_end, why = trimmed_end(start, asked, session["focus"], session["break"])

            # Trimmed back into the past (an end inside a break that's on now): finish at that break's start instead
            if session_end <= now:
                raise ValueError(f"that ends in the break that's on now; finish at {short_clock(session_end)} by "
                                 f"ending the session")
            session.update(end=session_end.isoformat(timespec="seconds"),
                           planned_end=session_end.isoformat(timespec="seconds"),
                           asked_end=asked.isoformat(timespec="seconds"))
            note = moved_words(why, session)

        # The card shown again, or closed until asked for
        if card in ("show", "close"):
            session["card_closed"] = card == "close"
        elif card:
            raise ValueError("card must be show, close or empty")
        state["session"] = session
        write_state(state)
    return {"changed": status(now), "note": note}

# End the session now: its switches stop, and the card says it's finished (for 10 minutes)
def end_session(now=None):
    now = (now or datetime.datetime.now()).replace(microsecond=0)
    # One change to the file at a time
    with state_lock:
        state = read_state()
        session = state.get("session")

        # Only a session not yet finished can end
        if not is_running(session, now):
            return {"ended": False, "note": "there's no study session on"}

        # Not started yet: it's just called off; otherwise it ends now
        if now < datetime.datetime.fromisoformat(session["start"]):
            state["session"] = None
        else:
            session.update(end=now.isoformat(timespec="seconds"), ended_early=True, card_closed=False)
        write_state(state)
    stop_study_ring()
    done, total = focus_count(session, now)
    return {"ended": True, "blocks_done": done, "blocks": total,
            "said": f"That's it for now: {done} of {total} blocks done."}

# A switch's words as the card's two big lines while it rings: "Break time, 15 minutes." → "Break time", "15 minutes."
def ring_lines(line):
    first, _, second = line.rpartition(", ")

    # A line without a comma goes on the first line alone
    if not first:
        return second.rstrip("."), ""
    return first, second

# Every switch the session rings for, in order: (moment, what it says). A later start rings too; an early end doesn't.
def switches(session):
    found = []
    session_blocks = blocks(session)

    # The start, when it came later than the session was set up
    if session.get("ring_start") and session_blocks:
        found.append((session_blocks[0]["start"], f"Time to focus, {minute_words(block_minutes(session_blocks[0]))}."))

    # Each block after the first
    for block in session_blocks[1:]:
        # A break, or back to focus
        if block["kind"] == "break":
            found.append((block["start"], f"Break time, {minute_words(block_minutes(block))}."))
        else:
            found.append((block["start"], f"Back to it, {minute_words(block_minutes(block))}."))

    # The end, unless it was ended early
    if not session.get("ended_early"):
        found.append((datetime.datetime.fromisoformat(session["end"]), "That's the session, done."))
    return found

# The wall card's parts for each stretch of the session, worked out here so the wall only picks the one for now and
# fills in the minutes left: {"from", "to", "kind", "line1", "line2", "tone", "small" (with {left}), "bar"}
def card_segments(session):
    start = datetime.datetime.fromisoformat(session["start"])
    end = datetime.datetime.fromisoformat(session["end"])
    made = min(datetime.datetime.fromisoformat(session.get("made") or session["start"]), start)
    session_blocks = blocks(session)
    segments = []

    # Waiting for a later start
    if made < start:
        segments.append({"from": made, "to": start, "kind": "before", "line1": "Starting",
                         "line2": f"at {card_clock(start)}.", "tone": "gray",
                         "small": f"{session['focus']} on, {session['break']} off, {short_clock(start)} to "
                                  f"{short_clock(end)}", "bar": "empty"})

    # Each block, saying what comes after it
    for index, block in enumerate(session_blocks):
        # Focus or a break
        if block["kind"] == "focus":
            line1, tone = "Focus", "amber"
        else:
            line1, tone = "Take a break", "green"
        segments.append({"from": block["start"], "to": block["end"], "kind": block["kind"], "line1": line1,
                         "line2": f"until {card_clock(block['end'])}.", "tone": tone,
                         "small": "{left} left, " + then_words(session_blocks, index), "bar": "fill"})
    done, total = focus_count(session, end)
    segments.append({"from": end, "to": end + FINISHED_SHOWN, "kind": "finished", "line1": "That's it",
                     "line2": "for now.", "tone": "gray", "small": f"{done} of {total} blocks done", "bar": "full"})

    # Times as text for the page
    for segment in segments:
        segment.update({"from": segment["from"].isoformat(timespec="seconds"),
                        "to": segment["to"].isoformat(timespec="seconds")})
    return segments

# What the wall's live feed carries: None when there's no card to show, else {"id", "closed", "segments"}
def wall_state(now=None):
    now = now or datetime.datetime.now()
    session = saved_session()

    # Nothing to show once the finished card's time is up
    if not session or where(session, now)["state"] == "over":
        return None
    return {"id": session["id"], "closed": bool(session.get("card_closed")), "segments": card_segments(session)}

# Return True while the Study timer card is up on the wall (not closed)
def card_showing(now=None):
    shown = wall_state(now)
    return bool(shown) and not shown["closed"]

# The switches due to ring now: those after last_check and up to now, only the latest when several are (it says
# what's on now), and none missed by more than LATE_LIMIT
def due_switch(session, last_check, now):
    due = [(moment, line) for moment, line in switches(session) if last_check < moment <= now]

    # Nothing due, or only something long missed
    if not due or now - due[-1][0] > LATE_LIMIT:
        return None
    return due[-1]

# Rings the session's switches when they come due
class StudyScheduler:
    # Start checking every second in the background
    def __init__(self):
        global scheduler
        scheduler = self
        self.stopped = False  # Set to end this loop, when a new one takes over (a restart)
        threading.Thread(target=self.run, name="study", daemon=True).start()

    # Background loop: ring the switch that came due since the last check
    def run(self):
        # Runs for the life of the program; a failed check is logged and retried
        while not self.stopped:
            # Report problems but keep checking
            try:
                self.check(datetime.datetime.now())
                health.worked("study")
            except Exception as error:
                log.error("Study session check failed: %s", error)
                health.failed("study", error)
            time.sleep(CHECK_SECONDS)

    # One check: note the time (so a restart neither repeats nor skips a switch), then ring what's due
    def check(self, now):
        state = read_state()
        session = state.get("session")
        saved = state.get("checked")
        last_check = max(datetime.datetime.fromisoformat(saved) if saved else now - LATE_LIMIT, now - LATE_LIMIT)

        # Nothing on, or nothing new since the last check
        if not session or last_check >= now:
            return
        # One change to the file at a time
        with state_lock:
            state = read_state()
            state["checked"] = now.isoformat(timespec="seconds")
            write_json(STUDY_PATH, state)
        due = due_switch(session, last_check, now)

        # Ring it, the way timers ring, waiting for any other ringing to finish first
        if due:
            self.ring(session, due[1])

    # Ring one switch until it's stopped (up to 5 minutes), saying what's next
    def ring(self, session, line):
        log.info("Study session: %s", line)

        # Only with the timers running (they own the speaker's ringing)
        if not timers.scheduler:
            return
        with timers.ring_lock:
            timers.scheduler.ring({"id": "study-" + session["id"], "kind": "study", "label": "Study session",
                                   "line": line})

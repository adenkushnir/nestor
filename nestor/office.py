# John's office on the wall: what Claude Code is doing in each of its sessions (working, needs you, done), which the
# office shows as tabs, John typing and his ringing phone, what finished today for the filing cabinet, and which line
# John says to Claude's news and to a tap. Kept in memory only, so a restart starts with an empty office.
import datetime
import threading
from nestor import office_lines
STATES = ("working", "needs", "done", "gone")
POSES = ("", "sit", "typing", "phone", "feet", "rain", "file", "dozing", "lampoff")  # "" lets the office choose
DONE_MINUTES = 10  # A finished session's tab stays this long
STALE_HOURS = 6  # A session not heard from in this long is forgotten
FORCED_SECONDS = 20  # A pose forced from the test page lasts this long, then the office chooses again
MAX_PROJECT = 40
MAX_QUESTION = 300
lock = threading.Lock()
sessions = {}  # By id: {"id", "project", "state", "question", "since" and "started" (ISO times)}
closed = []  # What finished today, newest first: {"project", "at" (ISO time)}
forced_pose = ""  # A pose forced from the test page ("" when the office chooses)
forced_until = None  # When the forced pose ends
listeners = []  # Called after every change (the wall's live feed)

# Tell everyone listening that the office changed
def changed():
    # Each listener in turn
    for listener in listeners:
        listener()

# A time as the wall shows it: "6:41 PM"
def clock_text(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

# Note what a Claude Code session is doing: "working", "needs" (it asked something: question), "done" or "gone" (the
# session closed). Returns John's line about it when it's news (Claude just started needing you, or just finished a
# turn that took at least min_seconds, when that's given), otherwise "".
def set_session(session_id, project, state, question="", min_seconds=None, now=None):
    now = now or datetime.datetime.now()
    news = ""
    stamp = now.isoformat(timespec="seconds")
    session_id = str(session_id or "").strip()[:80]
    project = " ".join(str(project or "").split())[:MAX_PROJECT] or "Claude"
    question = " ".join(str(question or "").split()) if state == "needs" else ""

    # A very long question is cut, with dots to show it
    if len(question) > MAX_QUESTION:
        question = question[:MAX_QUESTION].rstrip() + "…"

    # Only the office's states, for a session with an id
    if state not in STATES or not session_id:
        raise ValueError(f"state must be one of {', '.join(STATES)}, with a session id")

    # One change at a time
    with lock:
        before = sessions.get(session_id)
        finished = state == "done" and (not before or before["state"] != "done")

        # A closed session leaves; a new state starts its clock; the same state again only updates its words
        if state == "gone":
            sessions.pop(session_id, None)
        elif not before or before["state"] != state:
            # A turn's clock runs on through Claude's questions, and starts again after it finished
            started = before["started"] if before and before["state"] != "done" else stamp
            sessions[session_id] = {"id": session_id, "project": project, "state": state, "question": question,
                                    "since": stamp, "started": started}
        else:
            before.update(project=project, question=question)

        # What just finished goes in today's closed list (each project once, with its latest time), and is news; so
        # is Claude starting to wait for you
        if finished:
            closed[:] = [{"project": project, "at": stamp}] + [item for item in closed if item["project"] != project]
            turn_start = datetime.datetime.fromisoformat(before["started"]) if before else now
            took = (now - turn_start).total_seconds()

            # A quick turn you were watching ends without a word
            if min_seconds is None or took >= min_seconds:
                news = office_lines.news_line("done", project, took)
        elif state == "needs" and (not before or before["state"] != "needs"):
            news = office_lines.news_line("needs", project)
    changed()
    return news

# What John says to a tap in his office: "john" (his report: the most pressing session, or a dry line), "tab" (a line
# about that session), "phone" (he reads what that session asks, or there's nobody on the line), "lamp" (it went off)
# or "radio" (a random line). Returns "" for anything else.
def tap_line(what, session_id="", now=None):
    now = now or datetime.datetime.now()
    state = office_state(now)
    session = next((item for item in state["sessions"] if item["id"] == session_id), None)

    # The report is about the most pressing session there is
    if what == "john":
        ranked = sorted(state["sessions"], key=lambda item: ("needs", "working", "done").index(item["state"]))
        session = ranked[0] if ranked else None

    # Each thing tapped has its own lines
    if what in ("john", "tab") and session:
        seconds = (now - datetime.datetime.fromisoformat(session["started"])).total_seconds()
        finished_at = clock_text(datetime.datetime.fromisoformat(session["since"]))
        return office_lines.session_line(session["state"], session["project"], seconds, finished_at)
    elif what == "john":
        last = state["closed"][0] if state["closed"] else {"project": "", "time": ""}
        return office_lines.quiet_line(last["project"], last["time"])
    elif what == "phone" and session and session["state"] == "needs":
        return office_lines.question_line(session["project"], session["question"])
    elif what == "phone":
        return office_lines.nobody_line()
    elif what == "lamp":
        return office_lines.lamp_line()
    elif what == "radio":
        return office_lines.radio_line(clock_text(now))
    return ""

# Force John's pose from the test page for a short while (one of POSES; "" lets the office choose again at once)
def force_pose(pose, now=None):
    global forced_pose, forced_until

    # Only poses there are pictures for
    if pose not in POSES:
        raise ValueError(f"pose must be one of {', '.join(name or 'empty' for name in POSES)}")
    forced_pose = pose
    forced_until = (now or datetime.datetime.now()) + datetime.timedelta(seconds=FORCED_SECONDS)
    changed()

# Empty the office: no sessions, nothing closed today, no forced pose
def clear():
    global forced_pose

    # Everything goes at once
    with lock:
        sessions.clear()
        closed.clear()
        forced_pose = ""
    changed()

# The office as the wall shows it: the sessions (the longest-running first), what finished today (newest first, with
# its time as text) and the forced pose while it lasts. Finished tabs leave after a while, and silent sessions are
# forgotten.
def office_state(now=None):
    now = now or datetime.datetime.now()

    # Tidy and read in one go, so a change can't land halfway
    with lock:
        # Each session's age decides whether it stays
        for session_id, session in list(sessions.items()):
            age = now - datetime.datetime.fromisoformat(session["since"])
            done_long_ago = session["state"] == "done" and age > datetime.timedelta(minutes=DONE_MINUTES)

            # Finished a while ago, or not heard from in hours
            if done_long_ago or age > datetime.timedelta(hours=STALE_HOURS):
                del sessions[session_id]
        closed[:] = [item for item in closed if datetime.datetime.fromisoformat(item["at"]).date() == now.date()]
        shown = sorted(sessions.values(), key=lambda session: session["started"])
        finished = [{"project": item["project"], "time": clock_text(datetime.datetime.fromisoformat(item["at"]))}
                    for item in closed]
        pose = forced_pose if forced_until and now < forced_until else ""
        return {"sessions": [dict(session) for session in shown], "closed": finished, "pose": pose}

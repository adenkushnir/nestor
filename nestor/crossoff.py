# Crossing things off at once: bills, assignments, packages, Datebook reminders and to-dos marked done by John or a tap
# on the wall show struck through right away (for the rest of the day, then they're gone), while Datebook on the phone
# catches up whenever it's next home; to-dos John adds show at once too, until Datebook sends them back
import datetime
import os
import secrets
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
CROSSED_PATH = os.path.join(DATA_DIR, "crossed_off.json")
KINDS = ("bills", "assignments", "packages", "reminders", "todos")  # what can be crossed off
KEEP_DAYS = 2  # crossed-off marks and added to-dos are forgotten after this long

# The saved marks: {"crossed": {"bills:12": {"at": ISO, "title": ...}}, "added": [{"key", "title", "day", "at"}]}
def read_marks():
    saved = read_json(CROSSED_PATH, {})
    return {"crossed": saved.get("crossed") or {}, "added": saved.get("added") or []}

# A thing's key: its kind and Datebook id ("bills:12"), or an added to-do's own key
def item_key(kind, item_id):
    return f"{kind}:{item_id}"

# Cross something off (kind and Datebook id), remembering when and what it was called; returns its key
def cross(kind, item_id, title="", now=None):
    now = now or datetime.datetime.now()

    # Only things that can be crossed off
    if kind not in KINDS:
        raise ValueError(f"only {', '.join(KINDS)} can be crossed off")
    marks = read_marks()
    key = item_key(kind, item_id)
    marks["crossed"][key] = {"at": now.isoformat(timespec="seconds"), "title": title}
    write_json(CROSSED_PATH, marks)
    return key

# Bring something crossed off back; returns True if it was crossed off
def uncross(kind, item_id):
    marks = read_marks()
    found = marks["crossed"].pop(item_key(kind, item_id), None)
    write_json(CROSSED_PATH, marks)
    return found is not None

# Add a to-do (its words and an optional day, "2026-12-04") that shows at once, until Datebook sends it back; returns
# it
def add_todo(title, day="", now=None):
    now = now or datetime.datetime.now()
    marks = read_marks()
    todo = {"key": "new-" + secrets.token_hex(4), "title": title.strip(), "day": day,
            "at": now.isoformat(timespec="seconds")}
    marks["added"].append(todo)
    write_json(CROSSED_PATH, marks)
    return todo

# Forget marks over two days old, and added to-dos Datebook has sent back (the same words)
def tidy(snapshot_todos, now=None):
    now = now or datetime.datetime.now()
    marks = read_marks()
    oldest = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    known = {str(todo.get("title") or "").strip().lower() for todo in snapshot_todos}
    crossed = {key: mark for key, mark in marks["crossed"].items() if mark["at"] >= oldest}
    added = [todo for todo in marks["added"] if todo["at"] >= oldest and todo["title"].lower() not in known]

    # Only a change is written
    if crossed != marks["crossed"] or added != marks["added"]:
        write_json(CROSSED_PATH, {"crossed": crossed, "added": added})

# The crossed-off time as the wall says it, "3:10 PM"
def clock(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

# A Datebook snapshot with the marks applied: things crossed off today get "crossed" ("3:10 PM"), ones crossed off
# before today are left out, and to-dos added here but not back from Datebook yet are added (with "pending")
def apply(snapshot, now=None):
    now = now or datetime.datetime.now()
    marks = read_marks()
    copy = dict(snapshot)
    lists = dict(copy.get("lists") or {})
    todos = list(copy.get("todos") or [])
    tidy(todos, now)
    copy["todos"] = todos + [{"id": todo["key"], "title": todo["title"], "day": todo["day"], "pending": True}
                             for todo in read_marks()["added"]]

    # Each kind of list, with its crossed-off things marked or left out
    for kind in KINDS:
        items = lists.get(kind) if kind in ("bills", "assignments", "packages") else copy.get(kind)

        # Only kinds the snapshot has
        if not isinstance(items, list):
            continue
        kept = []

        # Each thing: crossed off today, crossed off before today, or still to do
        for item in items:
            mark = marks["crossed"].get(item_key(kind, item.get("id")))
            at = datetime.datetime.fromisoformat(mark["at"]) if mark else None

            # Gone the day after, struck through on the day
            if at and at.date() < now.date():
                continue
            kept.append(dict(item, crossed=clock(at)) if at else item)

        # Lists keep their place; reminders and to-dos sit at the top of the snapshot
        if kind in ("bills", "assignments", "packages"):
            lists[kind] = kept
        else:
            copy[kind] = kept
    copy["lists"] = lists
    return copy

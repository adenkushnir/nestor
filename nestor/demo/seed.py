# The demo's made-up Datebook (a week like Aden's, with invented people and places), written for the demo's "today",
# and a pretend phone that stays "home" and does what John and the wall ask of Datebook straight away
import datetime
import json
import logging
import re
import threading
from nestor import crossoff
from nestor import datebook
from nestor.storage import read_json
from nestor.storage import write_json
log = logging.getLogger(__name__)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PHONE_CHECK_SECONDS = 20
next_id = 500  # Ids for plans added during the demo
seeded_day = None

# A date-time text ("2026-11-25T18:30") on a day some days from today
def at(today, days, clock):
    return f"{(today + datetime.timedelta(days=days)).isoformat()}T{clock}"

# One calendar event (only the parts given are filled in)
def event(event_id, title, start, end, place="", bring="", calendar="Personal", **more):
    return dict({"id": event_id, "title": title, "start": start, "end": end, "all_day": False, "place": place,
                 "calendar": calendar, "from": "", "bring": bring, "confirmation": "", "track_url": "",
                 "leave_by": "", "travel": ""}, **more)

# The whole made-up snapshot for a day
def snapshot_for(today):
    return {
        "events": [
            event("e1", "Dentist checkup", at(today, 0, "09:30"), at(today, 0, "10:15"), "Dr. Alvarez, 22 Elm Street",
                  "insurance card", leave_by=at(today, 0, "09:10"), travel="15 min drive"),
            event("e2", "Lunch with Priya", at(today, 0, "12:30"), at(today, 0, "13:30"), "Bean & Bloom Café"),
            event("e3", "Design review", at(today, 0, "15:00"), at(today, 0, "15:45"), "Video call", calendar="Work"),
            event("e4", "Fencing practice", at(today, 0, "16:45"), at(today, 0, "18:00"), "Riverside Fencing Club",
                  "mask, body cord, water", leave_by=at(today, 0, "16:20"), travel="20 min drive"),
            event("e5", "Dinner with Sam", at(today, 0, "19:30"), at(today, 0, "21:00"), "Lantern House, Harbor Street",
                  leave_by=at(today, 0, "18:25"), travel="10 min walk to Elmwood",
                  train={"departs": "18:38", "from": "Elmwood", "to": "Harbor Street", "id": "3862",
                         "arrives": "19:16"}),
            event("e6", "Call Maya about the trip", at(today, 0, "21:30"), at(today, 0, "21:45")),
            event("e7", "Work in the city", at(today, 1, "09:00"), at(today, 1, "17:00"), "Harbor Street office",
                  "laptop charger", calendar="Work", leave_by=at(today, 1, "07:35"), travel="10 min walk to Elmwood",
                  train={"departs": "07:48", "from": "Elmwood", "to": "Harbor Street", "id": "3812",
                         "arrives": "08:26"}),
            event("e8", "Fencing lesson with Coach Reyes", at(today, 1, "18:30"), at(today, 1, "19:30"),
                  "Riverside Fencing Club", "foil, glove"),
            event("e9", "Flight to Lisbon", at(today, 2, "19:35"), at(today, 3, "07:10"), "Newark Airport, Terminal B",
                  "passport", leave_by=at(today, 2, "16:30"), travel="train to the airport", early=120,
                  flight={"text": "On time · Gate B12", "late": False, "departs": at(today, 2, "19:35"),
                          "lands": at(today, 3, "07:10"), "to_city": "Lisbon", "number": "TP 202",
                          "terminal": "B", "gate": "B12"}),
            event("e10", "Belém walking tour", at(today, 3, "14:00"), at(today, 3, "16:30"), "Jerónimos Monastery"),
            event("e11", "Dinner at Taberna Azul", at(today, 4, "20:00"), at(today, 4, "22:00"), "Alfama, Lisbon"),
            event("e12", "Flight home", at(today, 6, "11:20"), at(today, 6, "14:40"), "Lisbon Airport",
                  flight={"text": "On time", "late": False, "departs": at(today, 6, "11:20"),
                          "lands": at(today, 6, "14:40"), "to_city": "Newark", "number": "TP 201"})],
        "waiting": [{"id": 12, "title": "Board games at Jake's", "start": at(today, 1, "20:00"), "end": "",
                     "all_day": False, "place": "Jake's place", "from": "Jake", "kind": "event", "change": ""}],
        "lists": {
            "bills": [{"id": 4, "title": "Electric bill", "due": today.isoformat()},
                      {"id": 5, "title": "Phone bill", "due": (today + datetime.timedelta(days=4)).isoformat()}],
            "assignments": [{"id": 6, "title": "Club newsletter draft", "due": at(today, 1, "17:00")}],
            "packages": [{"id": 7, "title": "Fencing gloves", "carrier": "UPS", "number": "1Z999AA10123456784",
                          "track_url": "", "expected": today.isoformat()}],
            "trips": [{"id": 3, "title": "Lisbon", "start": (today + datetime.timedelta(days=2)).isoformat(),
                       "end": (today + datetime.timedelta(days=6)).isoformat()}]},
        "notes": [{"id": 9, "text": "Locker code 2580"}],
        "reminders": [{"id": 10, "text": "Take out the recycling", "at": at(today, 0, "20:00")},
                      {"id": 11, "text": "Water the plants", "at": at(today, 1, "09:00")}],
        "todos": [{"id": 20, "title": "Book the airport taxi", "day": today.isoformat()},
                  {"id": 21, "title": "Sharpen the foil tips", "day": (today + datetime.timedelta(days=1)).isoformat()},
                  {"id": 22, "title": "Return the library books", "day": ""}],
        "trip": {"from": "EW", "to": "HS", "from_name": "Elmwood", "to_name": "Harbor Street"},
        "fencing": [{"name": "Senior Men's Foil", "where": "World Cup · Bonn", "start": at(today, 0, "08:00"),
                     "end": today.isoformat(), "live": False, "stage": "Table of 16",
                     "live_from": at(today, 0, "09:00"), "live_until": at(today, 0, "17:00")},
                    {"name": "Junior Men's Foil", "where": "December NAC · Denver", "start": at(today, 3, "08:00"),
                     "end": (today + datetime.timedelta(days=4)).isoformat(), "live": False, "stage": "",
                     "live_from": at(today, 3, "08:00"), "live_until": at(today, 3, "16:00")}]}

# Write the made-up snapshot for today, as if the phone had just sent it
def seed(today=None):
    global seeded_day
    today = today or datetime.date.today()
    write_json(crossoff.CROSSED_PATH, {})  # A fresh week has nothing crossed off, though it uses the same ids again
    datebook.save_state(snapshot_for(today))
    seeded_day = today
    log.info("Demo Datebook written for %s", today.isoformat())

# The current snapshot's parts (what save_state takes), as the phone sent them: without Nestor's crossed-off marks
def current_parts():
    state = read_json(datebook.STATE_PATH, {})
    return {part: state.get(part) or ({} if part in ("lists", "trip") else []) for part in datebook.SNAPSHOT_PARTS}

# A plan's words as a calendar event: a time like "7 pm" or "7:30am", a day like "tomorrow" or "friday"
def event_from_words(words, now):
    global next_id
    text = words.lower()
    clock = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", text)
    hour, minute = (int(clock.group(1)), int(clock.group(2) or 0)) if clock else (19, 0)

    # Read "pm" (and bare small numbers, which people mean as evening)
    if clock and clock.group(3) and clock.group(3).startswith("p") and hour < 12:
        hour += 12
    elif clock and not clock.group(3) and hour < 8:
        hour += 12
    day = now.date()

    # Tomorrow, a weekday, or today (tomorrow if the time has passed)
    if "tomorrow" in text:
        day += datetime.timedelta(days=1)
    elif any(name in text for name in WEEKDAYS):
        wanted = next(index for index, name in enumerate(WEEKDAYS) if name in text)
        day += datetime.timedelta(days=(wanted - day.weekday()) % 7 or 7)
    elif datetime.datetime.combine(day, datetime.time(hour % 24, minute)) < now:
        day += datetime.timedelta(days=1)
    title = re.sub(r"\b(tomorrow|today|tonight|on|at|this|next|" + "|".join(WEEKDAYS) + r")\b", " ", words,
                   flags=re.IGNORECASE)
    title = re.sub(r"\b\d{1,2}(:\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?", " ", title, flags=re.IGNORECASE)
    title = " ".join(title.split()).strip(" ,.") or "New plan"
    start = datetime.datetime.combine(day, datetime.time(hour % 24, minute))
    next_id += 1
    return event(f"d{next_id}", title[0].upper() + title[1:], start.isoformat(timespec="minutes"),
                 (start + datetime.timedelta(hours=1)).isoformat(timespec="minutes"))

# Do one Datebook action on the made-up snapshot, as Datebook would once the prompt is accepted
def apply_action(action, now):
    global next_id
    parts = current_parts()
    lists = parts["lists"]
    kind = action["action"]
    item = action.get("item")

    # Each action
    if kind == "new_plan":
        parts["events"].append(event_from_words(action["text"], now))
    elif kind == "add_journey":
        plan = json.loads(action["text"])
        parts["events"].append(event_from_words(plan.get("title") or action["text"], now) if isinstance(plan, dict)
                               else event_from_words(action["text"], now))
    elif kind == "add":
        added = [plan for plan in parts["waiting"] if str(plan["id"]) == str(item)]
        parts["events"] += [event(f"w{plan['id']}", plan["title"], plan["start"], plan.get("end") or plan["start"],
                                  plan.get("place", "")) for plan in added]
        parts["waiting"] = [plan for plan in parts["waiting"] if str(plan["id"]) != str(item)]
    elif kind == "ignore":
        parts["waiting"] = [plan for plan in parts["waiting"] if str(plan["id"]) != str(item)]
    elif kind == "todo":
        next_id += 1
        todo = json.loads(action["text"])
        parts["todos"].append({"id": next_id, "title": todo.get("title") or "", "day": todo.get("day") or ""})
    elif kind in ("done", "undone") and ":" in str(item):
        # Crossed off or brought back: Nestor's own marks already show it, struck through until tomorrow
        return
    elif kind == "done":
        parts["reminders"] = [entry for entry in parts["reminders"] if str(entry["id"]) != str(item)]

        # Bills, assignments and packages
        for name in list(lists):
            lists[name] = [entry for entry in lists[name] if str(entry.get("id")) != str(item)]
    datebook.save_state(parts)
    log.info("Demo phone did %s", kind)

# The pretend phone: always home, a fresh made-up week each new day, and actions done as soon as they're asked for
def phone_loop():
    # For the life of the program
    while True:
        now = datetime.datetime.now()
        datebook.last_seen = now

        # A new day (the demo clock ran past midnight) gets its own made-up week
        if now.date() != seeded_day:
            seed(now.date())

        # A failing action is logged and the phone carries on
        try:
            # Do each action that came in
            for action in datebook.take_actions(PHONE_CHECK_SECONDS):
                apply_action(action, datetime.datetime.now())
        except Exception as error:
            log.warning("The demo phone couldn't do that: %s", error)

# Write today's made-up week and start the pretend phone
def start():
    seed()
    datebook.last_seen = datetime.datetime.now()
    threading.Thread(target=phone_loop, name="demo-phone", daemon=True).start()

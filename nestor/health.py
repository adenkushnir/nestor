# What Nestor's background jobs and data feeds last did: when each last worked and its last error. Kept in memory and
# in data/health.json (so a restart doesn't forget them), for the health report Claude reads to see what's broken.
import datetime
import logging
import os
import threading
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
RECORDS_PATH = os.path.join(DATA_DIR, "health.json")
SAVE_SECONDS = 600  # A job that keeps working (or keeps failing the same way) is written to data/ this often
ERROR_LENGTH = 300  # The most of an error's words kept
started = datetime.datetime.now()  # When this Nestor started
lock = threading.Lock()
records = None  # Job or feed → {"ok_at": when it last worked, "note": what it got, "error": its last error, "error_at"}
saved_at = {}  # Job or feed → when its record was last written to data/
log = logging.getLogger(__name__)

# The record of a job or feed, with data/'s copy read the first time (call with the lock held)
def record(name):
    global records

    # Read what the last Nestor left, once
    if records is None:
        saved = read_json(RECORDS_PATH, {})
        records = saved if isinstance(saved, dict) else {}
    return records.setdefault(name, {})

# Write the records to data/ for a job or feed that just reported: at once when something changed for better or worse,
# otherwise only now and then (call with the lock held)
def save(name, now, at_once):
    # Only when it's time
    if at_once or name not in saved_at or (now - saved_at[name]).total_seconds() >= SAVE_SECONDS:
        saved_at[name] = now

        # A disk that can't be written must not stop the job that reported
        try:
            write_json(RECORDS_PATH, records)
        except OSError as error:
            log.warning("Couldn't save the health records: %s", error)

# Note that a job or feed just worked (note: a few words on what it got, for the report)
def worked(name, note=""):
    now = datetime.datetime.now()

    # One change to the records at a time
    with lock:
        entry = record(name)
        recovered = entry.get("error_at", "") > entry.get("ok_at", "")
        entry["ok_at"] = now.isoformat(timespec="seconds")
        entry["note"] = note
        save(name, now, recovered)

# Note that a job or feed just failed, with the reason
def failed(name, error):
    now = datetime.datetime.now()
    reason = (str(error) or type(error).__name__)[:ERROR_LENGTH]

    # One change to the records at a time
    with lock:
        entry = record(name)
        new = entry.get("error") != reason or entry.get("error_at", "") <= entry.get("ok_at", "")
        entry["error"] = reason
        entry["error_at"] = now.isoformat(timespec="seconds")
        save(name, now, new)

# A copy of a job or feed's record (empty when it never reported)
def read(name):
    # One look at the records at a time
    with lock:
        return dict(record(name))

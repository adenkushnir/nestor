# Queues messages and speaks them one batch at a time: chime, speech, then the speaker goes back to how it was.
# Alerts that arrive during quiet hours are saved and played once quiet hours end.
import datetime
import logging
import os
import queue
import threading
import time
from nestor import chime
from nestor import govee
from nestor import radio_voice
from nestor import spotify
from nestor import tts
from nestor.config import DATA_DIR
from nestor.quiet import QuietHours
from nestor.storage import read_json
from nestor.storage import write_json

# The audio library reads how long a speech file lasts (without it, the speech's word timings are used)
try:
    import soundfile
except ImportError:
    soundfile = None
MAX_TEXT_LENGTH = 1000
HELD_PATH = os.path.join(DATA_DIR, "held_alerts.json")
HISTORY_PATH = os.path.join(DATA_DIR, "alert_history.json")
HISTORY_KEPT = 200
REPEAT_HOURS = 12  # An alert with the same key as one in the last 12 hours is a repeat and isn't spoken again
log = logging.getLogger(__name__)

# Read the recent alerts, oldest first: dicts with time, text, source, status ("spoken", "held", "dropped" or
# "repeat"), held, and the key and expiry they came with (for the briefing and the wall display)
def read_history():
    return read_json(HISTORY_PATH, [])

# Add one alert to the history, keeping only the most recent ones
def add_to_history(text, source, status, key=None, expires=None):
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": text, "source": source, "status": status,
             "held": status == "held", "key": key, "expires": expires}
    write_json(HISTORY_PATH, (read_history() + [entry])[-HISTORY_KEPT:])

# True if an alert with this key came in during the last 12 hours (Datebook sends a notification again when it updates)
def is_repeat(key, now):
    since = (now - datetime.timedelta(hours=REPEAT_HOURS)).isoformat(timespec="seconds")
    return any(entry.get("key") == key and entry["time"] >= since for entry in read_history())

# Mark held alerts that expired before quiet hours ended as dropped in the history
def mark_dropped(texts):
    history = read_history()

    # The most recent held entry with each text is the one that was dropped
    for text in texts:
        # Search from the newest entry back
        for entry in reversed(history):
            # Only a held entry with the same text
            if entry["text"] == text and entry.get("status", "held" if entry.get("held") else "spoken") == "held":
                entry["status"] = "dropped"
                entry["held"] = False
                break
    write_json(HISTORY_PATH, history)

# True if an alert's expiry ("2026-11-17T18:40:00", or None for never) is still ahead
def still_fresh(expires, now):
    return not expires or datetime.datetime.fromisoformat(expires) > now

# Read the alerts held during quiet hours (saved to disk, so a restart overnight doesn't lose them), as dicts with
# text and expires; older saves held plain texts
def read_held():
    saved = read_json(HELD_PATH, [])
    return [entry if isinstance(entry, dict) else {"text": entry, "expires": None} for entry in saved]

# Save the list of held alerts
def write_held(held_alerts):
    write_json(HELD_PATH, held_alerts)

# How many seconds a speech file in the cache folder lasts, or None if that can't be told
def audio_seconds(file_name):
    # The file itself says how long it is; failing that, a second after its last word
    try:
        return soundfile.info(os.path.join(tts.CACHE_DIR, file_name)).duration
    except Exception:
        spans = tts.speech_spans(file_name)
        return spans[-1][1] + 1.0 if spans else None

# What a queued job's items add up to: ("spoken", None) when all played, ("failed", what went wrong) when any failed,
# ("interrupted", None) when John cut in first; a job whose items never got an outcome failed
def batch_result(outcomes, item_count):
    errors = [error for outcome, error in outcomes if outcome == "failed"]

    # Failures first, then a cut-short batch, then success
    if errors:
        return "failed", errors[0]
    elif len(outcomes) < item_count:
        return "failed", "the announcement stopped before this was played"
    elif any(outcome == "interrupted" for outcome, error in outcomes):
        return "interrupted", None
    else:
        return "spoken", None

# The event say() and sound() return: set once the messages were played or failed; result then says which
# ("spoken", "failed" or "interrupted") and error what went wrong
class Done(threading.Event):
    # Not finished yet
    def __init__(self):
        super().__init__()
        self.result = None
        self.error = None

    # Finish with a result (only the first one counts)
    def finish(self, result, error=None):
        # A finished event keeps its first result
        if not self.is_set():
            self.result = result
            self.error = error
            self.set()

# Speaks messages on the speaker in the order they arrive, never two at once
class Announcer:
    # Start the worker that plays queued messages, and the one that releases held alerts in the morning
    def __init__(self, speaker, settings, base_url):
        self.speaker = speaker
        self.base_url = base_url
        self.voice = settings.get("voice", "en-US-EmmaMultilingualNeural")
        self.voice_rate = settings.get("voice_rate", "+0%")
        self.voice_pitch = settings.get("voice_pitch", "+0Hz")  # e.g. "-4Hz" for a lower voice
        self.chime_file = chime.ensure_chime() if settings.get("chime", True) else None
        self.quiet_hours = QuietHours(settings.get("quiet_hours", ""))
        self.held_lock = threading.Lock()
        self.jobs = queue.Queue()
        self.playing = False  # True while a batch is being played
        self.speaking = False  # True while a batch with words in it (not just John's tones) is being played
        self.words_playing = False  # True from the moment a message's sound starts until its batch ends
        self.words = {"id": 0, "spans": []}  # The last message that started: its number, and when in it words come
        self.listeners = []  # Called (with nothing) when words start or stop playing: the wall moves John's mouth
        threading.Thread(target=self.run, name="announcer", daemon=True).start()
        threading.Thread(target=self.release_held, name="quiet-hours", daemon=True).start()

    # Queue one message, or a list to play together, and return an event set once spoken (or failed);
    # with_chime=False leaves out the chime (John's answers come straight after his own sounds). Nestor speaks at the
    # speaker's own volume (every change makes the speaker's sound); volume (0.0 to 1.0) is only for special cases.
    def say(self, texts, with_chime=True, volume=None):
        # A single message is a list of one
        if isinstance(texts, str):
            texts = [texts]
        texts = [text.strip()[:MAX_TEXT_LENGTH] for text in texts if text.strip()]
        done = Done()
        self.jobs.put((texts, done, with_chime, volume))
        return done

    # Queue a short sound (a WAV in the cache folder that lasts the given seconds, or one of John's short spoken clips
    # as an mp3) with no chime, and return an event set once it has played. Sounds don't count as speaking, so John
    # keeps what's said right after them.
    def sound(self, file_name, seconds, volume=None, content_type="audio/wav"):
        done = Done()
        self.jobs.put(([{"sound": file_name, "seconds": seconds, "type": content_type}], done, False, volume))
        return done

    # True while something is playing or waiting to play (John doesn't listen then, so he doesn't hear the speaker)
    def busy(self):
        return self.playing or not self.jobs.empty()

    # Note that a message's words started playing on the speaker (spans: when in it they're spoken, [[start, end],
    # ...] in seconds) or that the words stopped, and tell whoever listens
    def set_words_playing(self, playing, spans=None):
        # Every new message is news; stopping only when something was playing
        if playing or self.words_playing:
            self.words_playing = playing

            # A message that starts gets the next number
            if playing:
                self.words = {"id": self.words["id"] + 1, "spans": spans or []}

            # Each listener hears about it
            for listener in self.listeners:
                listener()

    # Cut short whatever is playing and drop what's waiting to play (used when John is called over a ringing alarm)
    def interrupt(self):
        # Empty the queue, telling anyone waiting that their messages are finished
        while not self.jobs.empty():
            items, done, wants_chime, volume = self.jobs.get_nowait()
            done.finish("interrupted")
        self.speaker.interrupted.set()

    # Speak an alert now, or hold it during quiet hours; source says where it came from ("github", "reminder",
    # "datebook", ...). expires ("2026-11-17T18:40:00") drops it if it can't be spoken by then, and key skips repeats.
    # Returns what happened: "spoken", "held", "dropped" or "repeat". With wait_seconds, a spoken alert is waited on
    # (up to that long) and the result is how it really went: "spoken", "failed", "interrupted", or "queued" if it
    # hasn't finished by then.
    def alert(self, text, source="other", expires=None, key=None, wait_seconds=None):
        text = text.strip()[:MAX_TEXT_LENGTH]
        now = datetime.datetime.now()
        done = None

        # Every alert goes in the history; at night it is also saved for the morning instead of spoken
        with self.held_lock:
            # Skip repeats and alerts that are already too late, otherwise hold or speak
            if key and is_repeat(key, now):
                status = "repeat"
                log.info("Skipping a repeat: %s", text)
            elif not still_fresh(expires, now):
                status = "dropped"
                log.info("Dropping an alert that came in too late: %s", text)
            elif self.quiet_hours.is_quiet():
                status = "held"
                write_held(read_held() + [{"text": text, "expires": expires}])
                log.info("Holding until quiet hours end: %s", text)
            else:
                status = "spoken"
                done = self.say(text)

                # The lights flash along (white, or amber for a leave-by and red for "leave now")
                if govee.lights:
                    govee.lights.alert(text, source, key or "")

            # An alert that is waited on goes in the history once it's known how it went
            if not (done and wait_seconds):
                add_to_history(text, source, status, key, expires)

        # Wait to hear how it went, when asked to
        if done and wait_seconds:
            done.wait(wait_seconds)
            status = done.result if done.result in ("spoken", "failed", "interrupted") else "queued"
            add_to_history(text, source, "spoken" if status == "queued" else status, key, expires)
        return status

    # Background loop: once quiet hours are over, play any alerts that were held
    def release_held(self):
        # Check every 30 seconds for the life of the program
        while True:
            self.release_now()
            time.sleep(30)

    # If it isn't quiet hours, play the alerts held overnight (dropping the ones that went stale) and return the event
    # set once they have played; None if there was nothing to play
    def release_now(self):
        # Held alerts wait until quiet hours are over
        if self.quiet_hours.is_quiet():
            return None

        # Take the held alerts, so they are played only once
        with self.held_lock:
            held_alerts = read_held()

            # Empty the saved list now that they are about to play, and drop the ones that went stale
            if held_alerts:
                write_held([])
                now = datetime.datetime.now()
                stale = [alert["text"] for alert in held_alerts if not still_fresh(alert["expires"], now)]
                held_alerts = [alert["text"] for alert in held_alerts if still_fresh(alert["expires"], now)]

                # Note the stale ones in the history
                if stale:
                    mark_dropped(stale)
                    log.info("Dropped %d held alerts that went stale overnight", len(stale))

        # Nothing left to play
        if not held_alerts:
            return None
        count_words = "one message" if len(held_alerts) == 1 else f"{len(held_alerts)} messages"
        return self.say([f"While you were asleep, {count_words} came in."] + held_alerts)

    # Worker loop: wait for messages, and play everything that is waiting as one batch
    def run(self):
        # Runs for the life of the program
        while True:
            batch = [self.jobs.get()]

            # Pick up any other messages that arrived meanwhile, so the music is interrupted only once
            while not self.jobs.empty():
                batch.append(self.jobs.get_nowait())
            volumes = [volume for items, done, wants_chime, volume in batch if volume is not None]
            self.playing = True
            self.speaking = any(not isinstance(item, dict) for items, done, wants_chime, volume in batch
                                for item in items)
            outcomes = []

            # A failed batch is logged and the worker carries on with the next one
            try:
                outcomes = self.announce([item for items, done, wants_chime, volume in batch for item in items],
                                         any(wants_chime for items, done, wants_chime, volume in batch),
                                         max(volumes) if volumes else None)
            except Exception as error:
                log.error("Announcement failed: %s", error)
                outcomes = [("failed", str(error))] * sum(len(items) for items, done, wants_chime, volume in batch)
            finally:
                self.playing = False
                self.speaking = False
                position = 0

                # Tell everyone waiting on these messages how their own ones went
                for items, done, wants_chime, volume in batch:
                    own = outcomes[position:position + len(items)]
                    position += len(items)
                    done.finish(*batch_result(own, len(items)))

    # Play a list of messages and sounds: make the audio first, then the chime (if wanted), each item in turn, and
    # restore the speaker. A message is text; a sound is {"sound": file name, "seconds": length}. interrupt() ends the
    # batch early. A chime or item that fails is logged and the rest still play. Returns each item's outcome, in
    # order: ("played", None), ("failed", what went wrong) or ("interrupted", None).
    def announce(self, items, wants_chime=True, volume=None):
        # An empty batch has nothing to say
        if not items:
            return []
        outcomes = []
        audio = [item if isinstance(item, dict) else {"text": item, "speech": radio_voice.speech(item, self.voice,
                 self.voice_rate, self.voice_pitch)} for item in items]  # the radio voice while it's on
        saved = self.speaker.snapshot()
        self.speaker.interrupted.clear()
        spotify.duck()  # Spotify on the phone or laptop goes quieter while Nestor speaks

        # Whatever happens while playing, the volume (if changed), earlier media and Spotify's volume get restored
        try:
            # The volume only changes when asked for, since each change makes the speaker's sound
            if volume is not None:
                self.speaker.set_volume(volume)

            # The chime is optional in config.yaml, and left out for John's sounds and answers; one that fails doesn't
            # stop the words
            if self.chime_file and wants_chime:
                # A failed chime is only noted
                try:
                    self.speaker.play_and_wait(self.media_url(self.chime_file), "audio/wav",
                                               expected_seconds=chime.CHIME_SECONDS)
                except RuntimeError as error:
                    log.warning("The chime didn't play (%s); going on with the words", error)

            # Play each sound or message in turn, stopping if John cuts in
            for item in audio:
                # Once John cuts in, the rest of the batch is skipped
                if self.speaker.interrupted.is_set():
                    outcomes.append(("interrupted", None))
                    continue

                # A sound or message that fails is noted, and the next one still plays
                try:
                    result = self.play_item(item)
                except RuntimeError as error:
                    log.error("Announcement failed: %s", error)
                    outcomes.append(("failed", str(error)))
                    continue
                outcomes.append(("interrupted" if result == "interrupted" else "played", None))
        finally:
            self.set_words_playing(False)
            self.speaker.restore(saved, restore_volume=volume is not None)
            spotify.undo_duck()
        return outcomes

    # Play one sound or message; returns "done" or "interrupted" (raises RuntimeError if the speaker didn't play it)
    def play_item(self, item):
        # Sounds (short WAVs and John's spoken clips) are timed by their known length; messages are speech
        if "sound" in item:
            return self.speaker.play_and_wait(self.media_url(item["sound"]), item.get("type", "audio/wav"),
                                              expected_seconds=item["seconds"])
        log.info("Speaking: %s", item["text"])
        spans = tts.speech_spans(item["speech"])
        return self.speaker.play_and_wait(self.media_url(item["speech"]), "audio/mpeg",
                                          on_start=lambda: self.set_words_playing(True, spans),
                                          length_seconds=audio_seconds(item["speech"]))

    # Address the speaker uses to fetch a file from Nestor's web server
    def media_url(self, file_name):
        return f"{self.base_url}/media/{file_name}"

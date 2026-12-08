# Talking to John without "Hey John": typed in the demo page's chat, or said while holding its talk button. One
# conversation with Claude is shared with hands-free John, so a follow-up works whichever way it's asked.
import logging
import threading
from nestor import clips
from nestor import routines
from nestor import wall_live
from nestor.demo import state
from nestor.sounds import play_sound
log = logging.getLogger(__name__)
ANSWER_TIMEOUT_SECONDS = 180
THINKING_AFTER_SECONDS = 2.5  # Say a thinking line ("One sec chief.") if Claude takes longer than this
turn_lock = threading.Lock()  # One turn at a time, whichever way it was asked
brain = None  # The shared Brain, made when the demo starts
announcer = None
settings = {}
ears_ready = False  # True once John's microphone and speech-to-text have loaded (for hold-to-talk and Hey John)

# Make the shared brain (John's conversation with Claude) as soon as Nestor starts, so typing works at once
def start(the_announcer, the_settings, api_key, rail):
    global brain, announcer, settings
    from nestor.brain import Brain
    announcer = the_announcer
    settings = the_settings
    brain = Brain(the_announcer, the_settings, api_key, rail)

# Say a line while a longer answer is on its way; the thinking taps if it can't be made
def say_thinking_line():
    # The speech service may be unreachable for a moment
    try:
        clips.play_clip(announcer, "thinking")
    except Exception as error:
        log.warning("Couldn't say John's thinking line: %s", error)
        play_sound(announcer, "thinking")

# Ask the brain, saying a thinking line if it takes a while; a failure is said out loud rather than left as silence
def ask_brain(heard):
    thinking = threading.Timer(THINKING_AFTER_SECONDS, say_thinking_line)
    thinking.start()

    # Claude may be unreachable
    try:
        return brain.ask(heard)
    except Exception as error:
        log.error("John couldn't answer: %s", error)
        play_sound(announcer, "error")
        return "Sorry, I couldn't reach Claude just now."
    finally:
        thinking.cancel()

# One turn: show what was said, glow amber while John thinks, then show and speak his answer with the glow on
def turn(heard, how):
    from nestor.john import routine_for  # Imported here only: John's module loads slowly
    heard = heard.strip()

    # Nothing to answer
    if not heard:
        state.add("note", "John didn't catch that.")
        return
    # One turn at a time; hands-free John waits for this too
    with turn_lock:
        state.add("me", heard, how)

        # Good morning and goodnight run straight away, without Claude
        try:
            # The routines speak for themselves
            if routine_for(heard) == "start_my_day":
                wall_live.set_john("talking")
                state.add("note", "Starting your day.")
                routines.start_my_day(announcer, settings)
                return
            elif routine_for(heard) == "goodnight":
                wall_live.set_john("talking")
                state.add("note", "Goodnight routine.")
                routines.goodnight(announcer, settings)
                return
            wall_live.set_john("thinking")
            answer = ask_brain(heard)
            wall_live.set_john("talking")

            # Some tools speak for themselves and leave no answer
            if answer:
                state.add("john", answer)
                announcer.say(answer, with_chime=False).wait(ANSWER_TIMEOUT_SECONDS)
        finally:
            wall_live.set_john("idle")

# Start a typed turn in the background, so the page gets its answer through the live feed
def typed(text):
    threading.Thread(target=turn, args=(text, "Typed"), name="demo-typed", daemon=True).start()

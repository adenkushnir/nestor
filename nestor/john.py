# Hey John: listens on the microphone for "Hey John" (the words, checked by a tiny Whisper model whenever the speech
# detector hears a short phrase, or live by Vosk word-spotting on the board, or a trained openWakeWord model if there
# is one), records until you stop talking,
# turns it into text on this computer (faster-whisper, or Vosk on the Tinker Board), asks the brain, and speaks the
# answer, then listens a few seconds for a follow-up. Only "Goodnight John" and "Good morning John" work in one breath.
import logging
import os
import re
import threading
import time
from collections import deque
import numpy
import openwakeword.utils
from openwakeword.model import Model as WakeWordModel
from openwakeword.vad import VAD
from nestor import card_types
from nestor import clips
from nestor import govee
from nestor import mic_mute
from nestor import routines
from nestor import spotify
from nestor import timers
from nestor import wall_live
from nestor.brain import Brain
from nestor.config import PROJECT_DIR
from nestor.microphone import FRAME_LENGTH
from nestor.microphone import open_microphone
from nestor.sounds import play_sound
from nestor.speech_to_text import load_speech_to_text
from nestor.speech_to_text import load_wake_speech_to_text
from nestor.speech_to_text import VoskSpotter
from nestor.speech_to_text import VoskText
from nestor.trains import RailData
SAMPLE_RATE = 16000  # openWakeWord and Whisper both work at 16 kHz
FRAME_SECONDS = FRAME_LENGTH / SAMPLE_RATE
BASE_MODELS = ["hey_jarvis"]  # Fetching any built-in model also brings openWakeWord's shared audio and speech models
WAKE_PHRASE_SECONDS = 8  # The longest phrase checked for "Hey John" (long enough for a command in the same breath)
SILENCE_SECONDS = 0.8  # This long without speech after speaking ends the recording
MIN_SPEECH_SECONDS = 0.08  # One frame the detector is sure is a voice: enough for "no" or "stop"
GLOW_AFTER_SPEECH_SECONDS = 0.24  # How much voice John hears before the lights glow (a false wake leaves them alone)
FIRST_WAIT_SECONDS = 6  # After "Hey John", how long to wait for you to start talking
MAX_RECORD_SECONDS = 15
LOOKING_SECONDS = 15  # After showing a look on the lights, how long John waits for what you think of it
SPEAKER_QUIET_TIMEOUT = 120  # The longest John waits for the speaker to finish before listening for a follow-up
STOP_WORDS = {"stop", "cancel", "never mind", "nevermind", "nothing", "that's all", "thanks", "thank you"}
# Stray words speech-to-text hears on their own (often right after "Hey John"), which say nothing by themselves
FILLER_WORDS = {"the", "a", "an", "uh", "um", "er", "erm", "ah", "oh", "hmm", "huh", "mm", "and", "so", "they", "then",
                "it", "i", "you", "to", "of", "but", "well", "hey"}
MAX_MISSES = 2  # How many times in a row John says "Didn't catch that" before he stops listening
LEAD_IN_FRAMES = 6  # Audio kept from just before speech is noticed in a ringing gap, so a short "stop" isn't clipped
LIVE_LEAD_FRAMES = 5  # Audio from just before speech is noticed, sent to live hearing so the first word isn't clipped
RING_COMMAND_SECONDS = 2.5  # How long a command in a ringing gap can take
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
                "forty-five": 45, "forty five": 45, "fifty": 50, "sixty": 60}
ANSWER_TIMEOUT_SECONDS = 180
THINKING_AFTER_SECONDS = 2.5  # Say a thinking line ("One sec chief.") if Claude takes longer than this
CLIP_TIMEOUT_SECONDS = 8  # The longest John waits for a clip ("Yes boss?") to finish before listening anyway
# The phrases Vosk's word-spotting listens for on the board (everything else it hears is "[unk]")
SPOT_PHRASES = ["hey john", "hi john", "okay john", "hey john good morning", "hey john goodnight", "good morning john",
                "morning john", "goodnight john", "good night john", "night john", "start my day john"]
WAKE_FIRST_WORDS = {phrase.split()[0] for phrase in SPOT_PHRASES}  # The words a wake phrase can start with
MAX_WORDS_BEFORE_WAKE = 1  # Other words word-spotting may hear just before "Hey John" (like "um"); more is talk (the TV)
SPOT_QUIET_SECONDS = 0.3  # After word-spotting hears "Hey John", this much quiet means you've stopped
SPOT_GAP_SECONDS = 0.3  # Audio missing for longer than this (a conversation, the speaker talking) starts it afresh
TALK_OVER_PHRASES = ["never mind", "forget it"]  # Said over John while he answers, these cut him off (on the board)
TALK_OVER_FRAMES = 3  # How many frames in a row word-spotting must hear one before he's cut off (0.24 s)
NEVER_MIND = re.compile(r"\b(never ?mind|forget (about )?it)\b")
CLIPPED_NEVER_MIND = {"remind", "mind", "re mind", "ever mind"}  # "Never mind" with its start cut off, said alone
MAX_NEVER_MIND_WORDS = 5  # A longer phrase with "never mind" in it is probably a new question, for Claude
WAKE_PHRASE = re.compile(r"\b(hey|hi|okay|ok),?\s+(john|jon|jarvis)\b[,.!?]*", re.IGNORECASE)
# "Hey John" at the start of a phrase, with at most one word before it (like "um")
WAKE_START = re.compile(r"^\W*(?:\w+\W+)?(hey|hi|okay|ok)\W+(john|jon)\b\W*", re.IGNORECASE)
# A request ending in ", John" (the comma is how speech-to-text writes talking to John, not about him)
WAKE_END = re.compile(r"^\W*(\w.*?)\s*,\s*(john|jon)\W*$", re.IGNORECASE)
# Morning and night greetings, which wake John even without a comma ("goodnight John"; Vosk sometimes hears "good
# morning" as "the morning")
GREETING_END = re.compile(
    r"^\W*((?:(?:good|the)\s*)?(?:morning|night)|start (?:my|the) (?:day|morning))\W+(john|jon)\W*$", re.IGNORECASE)
# A short request ending in John with no comma, for speech-to-text that writes no punctuation (Vosk)
PLAIN_END = re.compile(r"^\W*(\w.*?)\s+(john|jon)\W*$", re.IGNORECASE)
MAX_REQUEST_WORDS = 15  # Longer phrases ending in ", John" are probably talk, not a request
MAX_PLAIN_REQUEST_WORDS = 6  # Without a comma, only short phrases ending in John count, to limit waking by mistake
MORNING = re.compile(r"^((good|the) )?morning|start (my|the) (day|morning)|i'?m up$")
NIGHT = re.compile(r"^(good ?night|night|going to bed)$")
current = None  # The running John, so a tap on the wall can stop him
demo_talk = None  # The laptop demo's typed chat (nestor.demo.talk), when the demo runs
demo_state = None  # The laptop demo's page state (nestor.demo.state), when the demo runs
log = logging.getLogger(__name__)

# What was said without the wake phrase, which sometimes ends up in the recording ("What time is it? Hey John")
def without_wake_phrase(heard):
    return " ".join(WAKE_PHRASE.sub(" ", heard).split()).strip(" ,")

# How many other words word-spotting heard before the wake phrase ("[unk] [unk] hey john" is 2: it was heard mid-talk)
def words_before_wake(raw):
    before = 0

    # Each word until the one a wake phrase starts with
    for word in raw.split():
        # The wake phrase starts here
        if word in WAKE_FIRST_WORDS:
            break
        before += word == "[unk]"
    return before

# True if the words say something: at least one word that isn't a stray filler like "the" or "um"
def says_something(heard):
    return any(word not in FILLER_WORDS for word in re.findall(r"[\w']+", (heard or "").lower()))

# True if what was said ends the conversation: a stop word on its own ("thanks"), "never mind" heard with its start
# cut off ("remind" alone), or a short phrase with "never mind" or "forget it" in it ("oh never mind", "never mind John")
def wants_to_stop(heard):
    words = " ".join(re.sub(r"[^\w\s']", " ", (heard or "").lower()).split())
    short_never_mind = bool(NEVER_MIND.search(words)) and len(words.split()) <= MAX_NEVER_MIND_WORDS
    return words in STOP_WORDS or words in CLIPPED_NEVER_MIND or short_never_mind

# If John was called, what was asked ("" if nothing more was said); None if he wasn't. He's called by "Hey John" at
# the start (allowing one word before it, like "um"), by a short request ending in ", John", or by "good morning John"
# / "goodnight John". plain is for speech-to-text without punctuation, where a very short request ending in John counts.
def after_wake_words(heard, plain=False):
    start = WAKE_START.search(heard)
    end = WAKE_END.search(heard) or GREETING_END.search(heard)
    plain_end = PLAIN_END.search(heard) if plain else None

    # "Hey John" first, then a request or greeting ending with John, then (without punctuation) a short phrase
    if start:
        return heard[start.end():].strip()
    elif end and len(end.group(1).split()) <= MAX_REQUEST_WORDS:
        return end.group(1).strip()
    elif plain_end and len(plain_end.group(1).split()) <= MAX_PLAIN_REQUEST_WORDS:
        return plain_end.group(1).strip()
    return None

# The routine some words ask for straight away, with no need for Claude: "start_my_day" for "good morning" or
# "start my day", "goodnight" for "goodnight" or "night"; None for anything else
def routine_for(words):
    words = " ".join(re.sub(r"[^\w\s']", " ", words.lower()).split())

    # Morning, night, or neither
    if MORNING.fullmatch(words):
        return "start_my_day"
    elif NIGHT.fullmatch(words):
        return "goodnight"
    return None

# How many minutes were asked for, e.g. "snooze for two minutes" or "snooze 10 min" (None if no number was said)
def spoken_minutes(words):
    digits = re.search(r"(\d+)\s*(minute|min)", words)
    named = [value for name, value in NUMBER_WORDS.items() if re.search(rf"\b{name}\s+minute", words)]

    # Digits first, then numbers in words, then "half an hour" and "an hour"
    if digits:
        return int(digits.group(1))
    elif named:
        return max(named)
    elif "half an hour" in words:
        return 30
    elif re.search(r"\ban hour\b", words):
        return 60
    return None

# What's missing before John can run, as a list of problems; empty when ready
def missing_setup(settings, secrets):
    needs = [(bool(secrets.get("ANTHROPIC_API_KEY")), "ANTHROPIC_API_KEY in .env (Nestor's own Claude key)")]
    return [problem for ready, problem in needs if not ready]

# Where the trained "Hey John" model file is (relative names are in the project folder)
def wake_word_path(settings):
    return os.path.join(PROJECT_DIR, settings.get("john_wake_word", "hey_john.onnx"))

# The trained "Hey John" model to use, or None to listen for the words instead (no training needed)
def wake_word_model(settings):
    path = wake_word_path(settings)
    return path if os.path.exists(path) else None

# The Hey John listener, running in the background for the life of the service
class John:
    glow_waiting = False  # True in a conversation until the lights' glow starts (once you start talking)
    spotted = ""  # What word-spotting heard for the last wake, with "[unk]" for other words (for the log)

    # Keep what John needs and start listening in the background
    def __init__(self, announcer, settings, secrets):
        self.announcer = announcer
        self.settings = settings
        self.secrets = secrets
        self.follow_up_seconds = float(settings.get("john_follow_up_seconds", 5))
        self.cancelled = threading.Event()  # Set when he's told to stop mid-conversation (a tap on the wall)
        global current
        current = self
        self.speech_chance = float(settings.get("john_speech_threshold", 0.4))
        self.live = None  # Live hearing connected ahead of time for the next thing you say
        card_types.tap_listeners.append(self.heard_tap)  # a tap on a card's asking screen cuts him off

        # The laptop demo's chat and switches
        if settings.get("demo"):
            global demo_talk, demo_state
            from nestor.demo import state as demo_state
            from nestor.demo import talk as demo_talk
        threading.Thread(target=self.run, name="hey-john", daemon=True).start()

    # Stop the conversation now: the speaker stops, and he stops listening or drops the answer he's working on;
    # returns True if he was in a conversation
    def cancel(self):
        # Only a conversation can be stopped
        if wall_live.john_state == "idle":
            return False
        self.cancelled.set()
        self.announcer.interrupt()
        log.info("John was stopped from the wall")
        return True

    # A tap answered the card he's asking about: he stops talking (and listening) and says what comes next
    def heard_tap(self):
        # Only in a conversation
        if wall_live.john_state != "idle":
            self.announcer.interrupt()

    # Set up the wake word, speech detector, microphone, speech-to-text and brain, then wait for "Hey John" forever
    def run(self):
        # Anything that stops John from starting is logged; the rest of Nestor keeps running
        try:
            model = wake_word_model(self.settings)
            openwakeword.utils.download_models(BASE_MODELS)  # The shared audio and speech models (only the first time)
            self.wake_word = WakeWordModel(wakeword_models=[model], inference_framework="onnx") if model else None
            self.threshold = float(self.settings.get("john_wake_threshold", 0.5))
            self.speech = VAD()
            self.wake_speech = VAD()  # Its own detector, for noticing phrases that might start with "Hey John"
            self.recorder = open_microphone(self.settings.get("microphone", ""))
            log.info("Loading speech-to-text (%s); the first time may download it",
                     self.settings.get("speech_to_text", "whisper"))
            self.speech_to_text = load_speech_to_text(self.settings, self.secrets)
            self.wake_speech_to_text = None if model else load_wake_speech_to_text(self.settings, self.speech_to_text)
            self.plain = not (self.wake_speech_to_text or self.speech_to_text).punctuates  # For the "Hey John" check

            # Vosk (the board) spots the words live instead of writing down each whole phrase, which is far too slow there
            if isinstance(self.wake_speech_to_text, VoskText):
                self.spotter = VoskSpotter(self.wake_speech_to_text, SPOT_PHRASES)
            else:
                self.spotter = None
            self.spot_quiet = 0.0  # How long word-spotting has heard no voice
            self.spot_fed_at = 0.0  # When word-spotting was last fed a frame
            # Word-spotting for "never mind" said over John while he answers (the board only)
            self.talk_over = VoskSpotter(self.wake_speech_to_text, TALK_OVER_PHRASES) if self.spotter else None
            rail = RailData(self.secrets.get("NJT_USERNAME"), self.secrets.get("NJT_PASSWORD"))

            # The demo shares one brain with its typed chat, so follow-ups carry over
            if demo_talk:
                self.brain = demo_talk.brain
            else:
                self.brain = Brain(self.announcer, self.settings, self.secrets["ANTHROPIC_API_KEY"], rail)
            clips.prepare(self.announcer)  # His start words, thinking lines and "Didn't catch that", made ahead of time
        except Exception as error:
            log.error("Hey John couldn't start: %s", error)
            return
        log.info("Hey John is listening on %s (%s, %s)", self.recorder.selected_device,
                 "trained wake word model" if self.wake_word else
                 "spotting the words live" if self.spotter else "listening for the words", self.speech_to_text.name)
        self.gap_speech = VAD()  # Its own detector, for "stop" between bursts of ringing
        recent = deque(maxlen=LEAD_IN_FRAMES)
        self.held = []  # The demo's hold-to-talk audio, while its button is held
        self.recorder.start()

        # The demo page can use hold-to-talk and Hey John from now on
        if demo_talk:
            demo_talk.ears_ready = True
            demo_state.poke()

        # Wait for the wake word, then hold a conversation; problems are logged and listening carries on
        while True:
            # Keep listening even if one conversation fails
            try:
                frame = self.recorder.read()
                recent.append(frame)

                # In the demo, the hold-to-talk button and the Hey John switch come first
                if demo_talk and self.demo_frame(frame):
                    continue

                # A card tile tapped on the wall: he asks its question out loud. While something rings, a voice in
                # the gap between bursts may be a plain "stop"; otherwise "Hey John" starts a conversation (or a
                # greeting said with it runs)
                if card_types.wants_john.is_set():
                    self.talk(asked=True)
                    recent.clear()
                elif self.voice_in_ringing_gap(frame):
                    self.ring_command(list(recent))
                    recent.clear()
                elif self.heard_wake_word(frame, recent):
                    self.talk(self.first_words)
                    recent.clear()
            except Exception as error:
                log.error("Hey John had a problem: %s", error)
                play_sound(self.announcer, "error")
                time.sleep(1)

            # Make sure the microphone is running again for the next "Hey John"
            if not self.recorder.is_recording:
                self.recorder.start()

    # True if "Hey John" was just heard. With a trained model, it scores each moment; on the board, Vosk word-spotting
    # hears each moment live; otherwise, whenever the speech detector hears a phrase (and the speaker isn't talking),
    # a tiny Whisper model checks whether it starts with "Hey John". A morning or night greeting said with it is kept
    # in self.first_words; anything else said in the same breath is left out.
    def heard_wake_word(self, frame, recent):
        self.first_words = None

        # Muted from the wall, Claude or the phone: nothing wakes him
        if mic_mute.muted():
            return False

        # A trained model decides by itself; the words need a voice first, and never the speaker's own
        if self.wake_word:
            score = max(self.wake_word.predict(numpy.array(frame, dtype=numpy.int16)).values())

            # Clear the model's memory of the audio, so it doesn't fire twice
            if score >= self.threshold:
                log.info("Heard the wake word (score %.2f)", score)
                self.wake_word.reset()
            return score >= self.threshold
        elif self.announcer.busy():
            self.wake_speech.reset_states()
            return False
        elif self.spotter:
            rest = self.spotted_wake_word(frame)
        elif float(self.wake_speech.predict(numpy.array(frame, dtype=numpy.int16))) < self.speech_chance:
            return False
        else:
            self.wake_speech.reset_states()
            samples = self.record(1.0, lead_in=list(recent), max_seconds=WAKE_PHRASE_SECONDS, quietly=True)
            quick_words = self.transcribe(samples, self.wake_speech_to_text) if samples else ""
            rest = after_wake_words(quick_words, self.plain) if samples else None

        # Not "Hey John": ignored (and not logged, as it's just people talking)
        if rest is None:
            return False
        spotted = f" (spotted: {self.spotted})" if self.spotter else ""  # What word-spotting heard, for the log

        # Only a morning or night greeting said with his name is done at once; anything else said in the same breath
        # is left out, and he says his word and listens
        if rest and routine_for(rest):
            self.first_words = rest
            log.info("Heard \"Hey John\" and: %r%s", rest, spotted)
        else:
            log.info("Heard \"Hey John\"%s%s", f" (left out {rest!r})" if rest else "", spotted)
        return True

    # Word-spotting on one frame: what was asked with "Hey John" ("" if nothing), or None until he's called. Once
    # Vosk's guess has his name and you've been quiet a moment, the finished words decide (a guess of "hi john" from
    # "...said hi" finishes as just "hi"); a phrase Vosk finishes by itself decides too.
    def spotted_wake_word(self, frame):
        samples = numpy.array(frame, dtype=numpy.int16)

        # Audio was missed (a conversation, or the speaker talking): start afresh, so old sound isn't joined on
        if time.time() - self.spot_fed_at > SPOT_GAP_SECONDS:
            self.spotter.reset()
            self.wake_speech.reset_states()
            self.spot_quiet = 0.0
        self.spot_fed_at = time.time()
        finished, words = self.spotter.feed(samples)
        voice = float(self.wake_speech.predict(samples)) >= self.speech_chance
        self.spot_quiet = 0.0 if voice else self.spot_quiet + FRAME_SECONDS

        # Not finished: decide only once the guess has his name and you've stopped talking
        if not finished:
            # Keep listening until then
            if after_wake_words(words, plain=True) is None or self.spot_quiet < SPOT_QUIET_SECONDS:
                return None
            words = self.spotter.finish()
        rest = after_wake_words(words, plain=True)
        mid_talk = rest is not None and words_before_wake(self.spotter.raw) > MAX_WORDS_BEFORE_WAKE

        # "Hey John" in the middle of other talk (the TV, a conversation) isn't for him
        if mid_talk:
            log.info("Not woken by \"Hey John\" heard mid-talk (spotted: %s)", self.spotter.raw)
            rest = None

        # Called, or heard mid-talk: the next phrase starts afresh
        if rest is not None or mid_talk:
            self.spotted = self.spotter.raw
            self.spotter.reset()
            self.wake_speech.reset_states()
            self.spot_quiet = 0.0
        return rest

    # Hold a conversation, pausing any ringing timer or alarm meanwhile so John can be heard; first_words is a
    # morning or night greeting said with "Hey John", and asked starts with a card's question (its tile was
    # tapped)
    def talk(self, first_words=None, asked=False):
        ringing = timers.scheduler and timers.scheduler.ringing

        # Ringing is cut off at once and waits while John talks; it carries on afterwards unless it was stopped
        if ringing:
            timers.scheduler.paused.set()
            self.announcer.interrupt()
        self.announcer.start_talk()  # Alerts and Claude's news wait until you've finished talking

        # The lights glow aqua while John listens and thinks (the wall shows it too): at once for a tapped card's
        # question, otherwise once you start talking, so a false wake leaves them alone
        if asked:
            self.start_glow()
        else:
            self.glow_waiting = not first_words  # A greeting's routine sets the lights itself
        wall_live.set_john("listening")
        self.cancelled.clear()
        card_types.wants_john.clear()
        card_types.tapped.clear()

        # The ringing always resumes, the glow ends and the music comes back up, even if the conversation fails
        try:
            spotify.duck()  # Spotify on the phone or laptop goes quieter while John listens and answers

            # In the demo, a typed turn in progress finishes first
            if demo_talk:
                with demo_talk.turn_lock:
                    self.conversation(first_words, asked)
            else:
                self.conversation(first_words, asked)
        finally:
            spotify.undo_duck()

            # Live hearing connected for a follow-up that never came is closed
            if self.live:
                self.live.drop()
                self.live = None
            card_types.clear_asking()  # a card still asking when he stops closes, and nothing is made

            # Let ringing carry on
            if timers.scheduler:
                timers.scheduler.paused.clear()
            self.glow_waiting = False  # Too late for the glow to start now

            # The lights go back to what they showed
            if govee.lights:
                govee.lights.end_glow()
            wall_live.set_john("idle")
            self.cancelled.clear()  # A stop ends only this conversation; "Hey John" works again straight away
            self.announcer.end_talk()  # What came in meanwhile is said now

    # One conversation: listen (unless the question came with "Hey John"), answer, and keep going while follow-ups come
    # within a few seconds; asked starts it with the question of the card that's asking
    def conversation(self, first_words=None, asked=False):
        heard = first_words
        wait_seconds = FIRST_WAIT_SECONDS
        first_round = True
        asked_again = False  # True right after "Didn't catch that", which is its own cue to talk
        misses = 0

        # A card's question first (its tile was tapped); a greeting said with his name: a "got it" tone and straight
        # to it; otherwise he says his word ("Yes boss?")
        if asked:
            # Nothing to ask (a tap got there first)
            if not card_types.asking:
                return
            self.say_line(card_types.asking["question"])
            wait_seconds = card_types.ASK_SECONDS
        elif heard:
            self.recorder.stop()
            play_sound(self.announcer, "done")
        else:
            self.get_ready_to_hear()
            self.say_clip("start")

        # Each round is one thing said and John's answer
        while True:
            listening_fresh = first_round or asked_again

            # Live hearing connects while the follow-up tone plays
            if heard is None:
                self.get_ready_to_hear()

            # A follow-up: a soft tone says he's still listening, and the glow dims as the time runs out
            if not listening_fresh:
                play_sound(self.announcer, "followup")
                self.dim_glow(wait_seconds)
            wall_live.set_john("listening" if listening_fresh else "followup", 0 if listening_fresh else wait_seconds)
            heard = heard or self.listen(wait_seconds)
            self.dim_glow(0)
            first_round = asked_again = False

            # A tap on the asking screen got there first: he says the card's next question, or what was made, and
            # stops
            if card_types.tapped.is_set() and not self.cancelled.is_set():
                card_types.tapped.clear()
                heard = None

                # The card still asks: its next question
                if card_types.asking:
                    self.say_line(card_types.asking["question"])
                    wait_seconds = card_types.ASK_SECONDS
                    first_round = True
                    continue
                self.say_line((card_types.tap_result or {}).get("said") or "")
                return

            # Silence while a card asks: its question once more, then the card closes and nothing is made
            if heard is None and card_types.asking and not self.cancelled.is_set():
                again = card_types.silence()

                # Asked once more, or closed
                if again:
                    self.say_line(again)
                    wait_seconds = card_types.ASK_SECONDS
                    first_round = True
                    continue
                return

            # Nobody spoke, or he was told to stop: the conversation is over
            if heard is None or self.cancelled.is_set():
                return
            words = heard.lower().strip(" .!?,")
            ringing = timers.scheduler and timers.scheduler.ringing

            # Snooze or stop what's ringing, end on "never mind", ask again when too little was heard, or run good
            # morning / goodnight, without asking Claude
            if ringing and self.handle_ring_words(words):
                return
            elif wants_to_stop(words):
                return
            elif not says_something(words):
                misses += 1

                # After two misses in a row he stops listening rather than ask forever
                if misses > MAX_MISSES:
                    return
                self.get_ready_to_hear()
                self.say_clip("missed")
                heard = None
                wait_seconds = FIRST_WAIT_SECONDS
                asked_again = True
                continue
            elif routine_for(heard) == "start_my_day":
                routines.start_my_day(self.announcer, self.settings)
                return
            elif routine_for(heard) == "goodnight":
                routines.goodnight(self.announcer, self.settings)
                return
            misses = 0
            wall_live.set_john("thinking")

            # The demo page's chat shows what was heard
            if demo_talk:
                demo_state.add("me", heard, "Hey John")
            tapped_answer = card_types.answer_words(heard)  # a card's choice or quick pick said by name

            # A choice said answers the card at once; anything else is for Claude
            if tapped_answer:
                answer = tapped_answer.get("ask") or tapped_answer.get("said") or ""
            else:
                answer = self.answer(heard)

            # ...and what John answered
            if demo_talk and answer:
                demo_state.add("john", answer)

            # Stopped while thinking: the answer isn't said
            if self.cancelled.is_set():
                return
            wall_live.set_john("talking")

            # Speak the answer (some tools, like goodnight, speak for themselves) and wait until it's done
            if answer:
                self.speak_answer(answer)
            self.wait_for_quiet_speaker()

            # Stopped while talking: no follow-up
            if self.cancelled.is_set():
                return
            self.recorder.start()
            wait_seconds = LOOKING_SECONDS if self.brain.tools.showed_look else self.follow_up_seconds
            wait_seconds = card_types.ASK_SECONDS if card_types.asking else wait_seconds  # 8 s for a card's answer
            self.brain.tools.showed_look = False
            heard = None

            # No follow-up while music plays: the microphone would take the music for speech
            if spotify.music_playing():
                return

    # The demo's hold-to-talk button and Hey John switch, for one frame of audio: keep it while the button is held,
    # answer once it's let go, and ignore the microphone while Hey John is off. Returns True if the frame was used.
    def demo_frame(self, frame):
        # Held: keep the audio; let go: hear it and answer; Hey John off: ignore it
        if demo_state.holding.is_set():
            self.held.append(frame)
            return True
        elif self.held:
            samples = [sample for held_frame in self.held for sample in held_frame]
            self.held = []
            self.recorder.stop()
            play_sound(self.announcer, "done")
            heard = without_wake_phrase(self.transcribe(samples))
            log.info("Heard (hold to talk): %r", heard)
            demo_talk.turn(heard, "Hold to talk")
            self.recorder.start()
            self.wake_speech.reset_states()
            return True
        elif not demo_state.hands_free:
            self.wake_speech.reset_states()
            return True
        return False

    # Say a clip that asks you to talk, a different one each time: his word for being called ("Yes boss?") for "start",
    # or "Didn't catch that boss." for "missed". The microphone is off so he doesn't hear himself, then it listens;
    # the listening tone plays instead if the clip can't be made.
    def say_clip(self, kind):
        self.recorder.stop()

        # The speech service may be unreachable for a moment
        try:
            clips.play_clip(self.announcer, kind).wait(CLIP_TIMEOUT_SECONDS)
        except Exception as error:
            log.warning("Couldn't say John's %s clip: %s", kind, error)
            play_sound(self.announcer, "listening")
        self.recorder.start()

    # Dim the lights' glow to nothing over this many seconds (the follow-up window); 0 puts it back to full
    def dim_glow(self, seconds):
        # Only with lights
        if govee.lights:
            govee.lights.fade_glow(seconds)

    # Start the lights' aqua glow (nothing if it's on already or a signal is playing)
    def start_glow(self):
        # Only with lights
        if govee.lights:
            govee.lights.start_glow()

    # Say a line while a longer answer is on its way ("One sec chief."); the thinking taps if it can't be made
    def say_thinking_line(self):
        # The speech service may be unreachable for a moment
        try:
            clips.play_clip(self.announcer, "thinking")
        except Exception as error:
            log.warning("Couldn't say John's thinking line: %s", error)
            play_sound(self.announcer, "thinking")

    # True if something is ringing, the speaker is in a quiet gap between bursts, and this moment sounds like a voice
    def voice_in_ringing_gap(self, frame):
        # Only between bursts of ringing; the detector starts fresh for each gap
        if not (timers.scheduler and timers.scheduler.ringing) or self.announcer.busy():
            self.gap_speech.reset_states()
            return False
        return float(self.gap_speech.predict(numpy.array(frame, dtype=numpy.int16))) >= self.speech_chance

    # A voice was heard while something rings: record the few words (with the moment before), and stop or snooze if
    # that's what was said; anything else is ignored
    def ring_command(self, lead_in):
        timers.scheduler.paused.set()  # No burst starts over the words

        # Ringing carries on afterwards unless the words stopped it
        try:
            samples = self.record(RING_COMMAND_SECONDS, lead_in=lead_in)
            words = without_wake_phrase(self.transcribe(samples)).lower().strip(" .!?,") if samples else ""
            log.info("Heard while ringing: %r", words)

            # Words that aren't stop or snooze don't end the ringing
            if not self.handle_ring_words(words):
                log.info("That wasn't stop or snooze, so it keeps ringing")
        finally:
            timers.scheduler.paused.clear()

    # Stop or snooze what's ringing if the words say so ("stop", "turn it off", "snooze for 5 minutes"); returns True
    # if they did
    def handle_ring_words(self, words):
        # Snooze (for as long as said), stop, or neither
        if "snooze" in words:
            return timers.scheduler.snooze(spoken_minutes(words) or timers.SNOOZE_MINUTES)
        elif words in STOP_WORDS or "stop" in words or words.endswith("off") or "enough" in words:
            return timers.scheduler.stop()
        else:
            return False

    # Say the answer and wait until it's done; on the board, word-spotting listens over him meanwhile, and "never mind"
    # or "forget it" cuts him off (the conversation then ends with nothing more said)
    def speak_answer(self, answer):
        done = self.announcer.say(answer, with_chime=False)

        # Without word-spotting (the PC) he just talks
        if not self.talk_over:
            done.wait(ANSWER_TIMEOUT_SECONDS)
            return
        gives_up = time.time() + ANSWER_TIMEOUT_SECONDS
        heard_frames = 0
        self.talk_over.reset()
        self.recorder.start()

        # Listen over him until he's done: a "never mind" heard for long enough cuts him off, and he says nothing more
        while not done.is_set() and time.time() < gives_up and not self.cancelled.is_set():
            finished, words = self.talk_over.feed(self.recorder.read())
            whole_phrase = any(phrase in words for phrase in TALK_OVER_PHRASES)  # not just "mind" from his "remind"
            heard_frames = heard_frames + 1 if whole_phrase else 0

            # Cut off: the speaker stops and the conversation ends quietly
            if (finished and whole_phrase) or heard_frames >= TALK_OVER_FRAMES:
                log.info("Told %r while talking, so he stopped", words)
                self.cancelled.set()
                self.announcer.interrupt()
                break
        self.recorder.stop()

    # Wait until the speaker has finished everything queued (like a briefing a tool started), so John doesn't hear it
    # and answer the speaker instead of you
    def wait_for_quiet_speaker(self):
        gives_up = time.time() + SPEAKER_QUIET_TIMEOUT

        # Check a few times a second
        while self.announcer.busy() and time.time() < gives_up:
            time.sleep(0.2)

    # Listen until something is said within wait_seconds: a recording that caught a voice but no words is followed
    # by another while there's time. Returns the words ("" if nothing was understood), or None if nobody spoke.
    def listen(self, wait_seconds):
        ends = time.time() + wait_seconds

        # Record, and record again if nothing was understood and time is left (each with its own live hearing)
        while True:
            live = self.live or self.start_live()
            self.live = None
            samples = self.record(max(0.5, ends - time.time()), live=live)
            heard = without_wake_phrase(self.hear(samples, live))

            # Words heard (more than a stray "the"), nobody spoke, or out of time: stop listening
            if says_something(heard) or not samples or time.time() >= ends:
                self.recorder.stop()

                # The "got it" tone, except for "never mind" and the like, which end things in silence
                if not wants_to_stop(heard):
                    play_sound(self.announcer, "done")
                log.info("Heard: %r", heard)
                return heard if samples else None

    # Record from the microphone until speech ends; returns the samples, or [] if nobody spoke within wait_seconds.
    # The speech detector judges each moment, so quiet words count and beeps, alarms and background noise don't.
    # lead_in is audio already heard, where speech has started; quietly leaves out the log line (for phrases that may
    # just be people talking); live is live hearing, fed the recording from just before the speech starts.
    def record(self, wait_seconds, lead_in=None, max_seconds=MAX_RECORD_SECONDS, quietly=False, live=None):
        self.speech.reset_states()
        recorded = list(lead_in or [])
        speech_seconds = MIN_SPEECH_SECONDS if lead_in else 0.0
        quiet_seconds = 0.0
        fed = 0  # How many recorded frames live hearing has been sent
        best_chance = 0.0
        started = time.time()

        # Read frames until speech has been followed by a pause, the time runs out, or he's told to stop (or a tap
        # answered the card he's asking about)
        while time.time() - started < max_seconds and not self.cancelled.is_set() and not card_types.tapped.is_set():
            # Nestor talking on the speaker isn't the user: wait until it's done, then listen afresh (John's own
            # tones don't count, so words right after the listening tone are kept)
            if self.announcer.speaking:
                self.recorder.stop()
                self.wait_for_quiet_speaker()
                self.recorder.start()
                self.speech.reset_states()

                # Live hearing starts afresh too
                if live and fed:
                    live.clear()
                recorded, speech_seconds, quiet_seconds, best_chance, fed = [], 0.0, 0.0, 0.0, 0
                started = time.time()
                log.info("Waited for the speaker to finish before listening")
                continue
            frame = self.recorder.read()
            recorded.append(frame)
            chance = float(self.speech.predict(numpy.array(frame, dtype=numpy.int16)))
            best_chance = max(best_chance, chance)

            # Frames the detector thinks are a voice count as speech, the rest as a pause
            if chance >= self.speech_chance:
                speech_seconds += FRAME_SECONDS
                quiet_seconds = 0.0
            else:
                quiet_seconds += FRAME_SECONDS

            # You're really talking to John now: the lights start glowing (once a conversation)
            if self.glow_waiting and speech_seconds >= GLOW_AFTER_SPEECH_SECONDS:
                self.glow_waiting = False
                self.start_glow()

            # Once speech has started, live hearing gets the moment before it and then each frame as it comes
            if live and speech_seconds > 0:
                # Every frame not sent yet (only the last few from before the speech)
                for frame_to_send in recorded[max(fed, len(recorded) - 1 - LIVE_LEAD_FRAMES):]:
                    live.feed(frame_to_send)
                fed = len(recorded)

            # Done once speech is followed by a pause; give up if nobody starts talking in time
            if speech_seconds >= MIN_SPEECH_SECONDS and quiet_seconds >= SILENCE_SECONDS:
                break
            elif speech_seconds < MIN_SPEECH_SECONDS and time.time() - started > wait_seconds:
                log.info("No speech heard (the most voice-like moment scored %.2f; speech needs %.2f)", best_chance,
                         self.speech_chance)
                return []

        # A tap answered meanwhile: what was heard isn't the answer
        if card_types.tapped.is_set():
            return []

        # Phrases that may just be people talking aren't logged
        if not quietly:
            log.info("Recorded %.1f s (speech %.1f s)", len(recorded) * FRAME_SECONDS, speech_seconds)
        return [sample for frame in recorded for sample in frame]

    # Say a line and wait until the speaker's done, then listen again ("" says nothing)
    def say_line(self, line):
        wall_live.set_john("talking")

        # Only a line with words
        if line:
            self.announcer.say(line, with_chime=False).wait(ANSWER_TIMEOUT_SECONDS)
        self.wait_for_quiet_speaker()
        self.recorder.start()

    # Turn recorded samples into text ("" if nothing was said); speech_to_text is the one to use (the main one unless
    # given)
    def transcribe(self, samples, speech_to_text=None):
        return (speech_to_text or self.speech_to_text).transcribe(samples)

    # Start hearing the next thing said live, if the speech-to-text can (OpenAI); None otherwise
    def start_live(self):
        start = getattr(self.speech_to_text, "start_live", None)
        return start() if start else None

    # Connect live hearing ahead of time (while his word or a tone plays), so it's ready when you start talking
    def get_ready_to_hear(self):
        # One at a time
        if self.live is None:
            self.live = self.start_live()

    # The words of a recording ("" if nobody spoke): live hearing has them ready if it was used, otherwise they're
    # worked out now. Live hearing that isn't needed (nobody spoke, or he was stopped) is closed.
    def hear(self, samples, live):
        # Nothing to hear, the words live, or the usual way
        if not samples or self.cancelled.is_set():
            # Its connection isn't needed
            if live:
                live.drop()
            return ""
        elif live:
            return self.speech_to_text.finish_live(live, samples)
        return self.transcribe(samples)

    # Ask the brain, saying a thinking line if it takes a while, and playing the error sound if it fails
    def answer(self, heard):
        thinking = threading.Timer(THINKING_AFTER_SECONDS, self.say_thinking_line)
        thinking.start()

        # A failed answer is said out loud rather than left as silence
        try:
            return self.brain.ask(heard)
        except Exception as error:
            log.error("John couldn't answer: %s", error)
            play_sound(self.announcer, "error")
            return "Sorry, I couldn't reach Claude just now."
        finally:
            thinking.cancel()

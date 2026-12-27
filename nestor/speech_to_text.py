# Speech-to-text for Hey John: faster-whisper on a PC, or Vosk on a small board (like the Tinker Board), where Whisper
# is too slow and overheats the chip, or OpenAI in the cloud for what's asked after "Hey John" ("Hey John" itself is
# still heard on this computer). OpenAI can hear live, while you talk, so the words are ready just after you stop. Each
# turns 16 kHz recorded samples into text.
import base64
import io
import json
import logging
import os
import queue
import threading
import time
import wave
import numpy
from nestor.config import PROJECT_DIR
SAMPLE_RATE = 16000
DEFAULT_VOSK_MODEL = "vosk-model-small-en-us-0.15"
DEFAULT_OPENAI_MODEL = "gpt-transcribe"
DEFAULT_LIVE_MODEL = "gpt-live-transcribe"
OPENAI_TIMEOUT_SECONDS = 8  # Slower than this and the board's own speech-to-text hears it instead
LIVE_SAMPLE_RATE = 24000  # The only rate OpenAI's live hearing takes
LIVE_WAIT_SECONDS = 3  # After you stop, how long to wait for the live words before sending the recording instead
LIVE_IDLE_SECONDS = 40  # Live hearing given no audio for this long closes itself (it was never used)
LIVE_CLEAR = "clear"  # Queued to start the live audio afresh
LIVE_END = "end"  # Queued when the recording is over: the words are wanted
LIVE_DROP = "drop"  # Queued when the words aren't wanted after all
# Words John hears often that a speech model might otherwise spell wrong
KEYWORDS = ["John", "Nestor", "Datebook", "NJ Transit", "New Brunswick", "Penn Station", "Govee", "Spotify", "snooze",
            "foil", "never mind"]
log = logging.getLogger(__name__)

# faster-whisper with one of its models (e.g. "small.en"); writes punctuation, so "..., John" can be told apart
class WhisperText:
    punctuates = True

    # Load the model (the first time downloads it)
    def __init__(self, model_name):
        from faster_whisper import WhisperModel  # Imported here only: it doesn't install on the board
        self.name = f"Whisper {model_name}"
        self.model = WhisperModel(model_name, device="cpu", compute_type="int8")

    # The words in the samples ("" if nothing was said)
    def transcribe(self, samples):
        audio = numpy.array(samples, dtype=numpy.float32) / 32768.0
        segments, info = self.model.transcribe(audio, language="en", beam_size=1, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()

# Vosk with a model folder (relative names are in the project folder); lowercase words, no punctuation
class VoskText:
    punctuates = False

    # Load the model from its folder (downloaded by hand, see board/README.md)
    def __init__(self, model_folder):
        import vosk  # Imported here only: the PC doesn't need it
        vosk.SetLogLevel(-1)
        path = os.path.join(PROJECT_DIR, model_folder)

        # Without the folder Vosk would fail with an unclear error
        if not os.path.isdir(path):
            raise FileNotFoundError(f"The Vosk model folder {path} isn't there (see board/README.md)")
        self.name = f"Vosk {os.path.basename(path)}"
        self.vosk = vosk
        self.model = vosk.Model(path)

    # The words in the samples ("" if nothing was said)
    def transcribe(self, samples):
        recognizer = self.vosk.KaldiRecognizer(self.model, SAMPLE_RATE)
        recognizer.AcceptWaveform(numpy.array(samples, dtype=numpy.int16).tobytes())
        return json.loads(recognizer.FinalResult()).get("text", "").strip()

# Vosk listening all the time for a few set phrases, fed 80 ms of audio at a time; it only has to pick between those
# phrases, so it keeps up easily on the board and has the words the moment you stop
class VoskSpotter:
    # A recognizer on the model already loaded, which knows only the phrases (anything else comes out as "[unk]")
    def __init__(self, vosk_text, phrases):
        self.vosk = vosk_text.vosk
        self.model = vosk_text.model
        self.grammar = json.dumps(list(phrases) + ["[unk]"])
        self.fed = False
        self.raw = ""  # The last words given back, with "[unk]" for each other word heard (to tell talk around them)
        self.recognizer = self.vosk.KaldiRecognizer(self.model, SAMPLE_RATE, self.grammar)

    # Start afresh, forgetting the audio so far (only if any was fed)
    def reset(self):
        # A new recognizer takes no time, but there's no need to make one every frame
        if self.fed:
            self.recognizer = self.vosk.KaldiRecognizer(self.model, SAMPLE_RATE, self.grammar)
            self.fed = False

    # Feed one frame; returns (True, words) when Vosk finished a phrase by itself, else (False, its best guess so far)
    def feed(self, samples):
        self.fed = True

        # Vosk ends a phrase at a pause on its own; until then the guess can still change
        if self.recognizer.AcceptWaveform(numpy.array(samples, dtype=numpy.int16).tobytes()):
            self.raw = json.loads(self.recognizer.Result()).get("text", "")
            return True, spotted_words(self.raw)
        self.raw = json.loads(self.recognizer.PartialResult()).get("partial", "")
        return False, spotted_words(self.raw)

    # The words since the last reset, finished now; starts afresh after
    def finish(self):
        self.raw = json.loads(self.recognizer.FinalResult()).get("text", "")
        words = spotted_words(self.raw)
        self.fed = True
        self.reset()
        return words

# Word-spotting's words without the "[unk]" that stands for anything else said
def spotted_words(text):
    return " ".join(word for word in text.split() if word != "[unk]")

# OpenAI's speech-to-text in the cloud (gpt-transcribe): accurate and quick even on a small board, and it writes
# punctuation. If the service can't be reached in time, the board's own speech-to-text (fallback) hears it instead.
class OpenAIText:
    punctuates = True

    # Connect with Nestor's own OpenAI key; live_model hears while you talk ("" sends each recording once it's over)
    def __init__(self, model_name, api_key, fallback, live_model=""):
        from openai import OpenAI  # Imported here only: it's needed only when John hears in the cloud
        heard_by = f"{live_model} live, else {model_name}" if live_model else model_name
        self.name = f"OpenAI {heard_by}, or {fallback.name} if it can't be reached"
        self.model_name = model_name
        self.live_model = live_model
        self.client = OpenAI(api_key=api_key, timeout=OPENAI_TIMEOUT_SECONDS, max_retries=0)
        self.fallback = fallback

    # Start hearing the next request live (None when live hearing is off)
    def start_live(self):
        return LiveHearing(self.client, self.live_model) if self.live_model else None

    # The words of a recording that was fed to live hearing; if they don't come, the recording is sent as usual
    def finish_live(self, live, samples):
        words = live.finish()
        return words if words is not None else self.transcribe(samples)

    # The words in the samples ("" if nothing was said)
    def transcribe(self, samples):
        started = time.time()

        # No internet, a slow answer or a problem with the key: the board hears it instead
        try:
            result = self.client.audio.transcriptions.create(model=self.model_name,
                                                             file=("speech.wav", wav_bytes(samples), "audio/wav"),
                                                             languages=["en"], keywords=KEYWORDS)
        except Exception as error:
            log.warning("OpenAI couldn't hear it (%s); %s hears it instead", error, self.fallback.name)
            return self.fallback.transcribe(samples)
        log.info("OpenAI heard it in %.1f s", time.time() - started)
        return (result.text or "").strip()

# One request heard live by OpenAI: it connects in the background (while "Yes boss?" plays), the recording is fed in
# as it's made, and the words are ready a moment after you stop
class LiveHearing:
    # Start connecting to OpenAI's live hearing with this model
    def __init__(self, client, model_name):
        self.frames = queue.Queue()
        self.words = None  # Stays None if live hearing failed
        self.done = threading.Event()
        threading.Thread(target=self.run, args=(client, model_name), name="live-hearing", daemon=True).start()

    # Send one frame of 16 kHz samples
    def feed(self, frame):
        self.frames.put(frame)

    # Throw away what was sent so far (the recording started again)
    def clear(self):
        self.frames.put(LIVE_CLEAR)

    # The words, once the recording is over; None if they didn't come in time
    def finish(self):
        self.frames.put(LIVE_END)
        self.done.wait(LIVE_WAIT_SECONDS)
        return self.words

    # Close it without waiting for words (nobody spoke, or John was stopped)
    def drop(self):
        self.frames.put(LIVE_DROP)

    # Connect, send the audio as it comes, and wait for the words once it's over; any problem leaves words as None
    def run(self, client, model_name):
        # No internet, a slow answer or a problem with the key: the recording is sent the usual way instead
        try:
            with client.realtime.connect(extra_query={"intent": "transcription"}) as connection:
                transcription = {"model": model_name, "language": "en", "keywords": KEYWORDS}
                connection.send({"type": "session.update", "session": {"type": "transcription", "audio": {"input": {
                    "format": {"type": "audio/pcm", "rate": LIVE_SAMPLE_RATE}, "transcription": transcription,
                    "turn_detection": None}}}})

                # Pass the audio on until the recording ends (or isn't wanted)
                while True:
                    frame = self.frames.get(timeout=LIVE_IDLE_SECONDS)

                    # The markers: words wanted, not wanted, or start again; anything else is audio
                    if frame is LIVE_END:
                        break
                    elif frame is LIVE_DROP:
                        return
                    elif frame is LIVE_CLEAR:
                        connection.send({"type": "input_audio_buffer.clear"})
                    else:
                        audio = base64.b64encode(to_live_rate(frame).tobytes()).decode()
                        connection.send({"type": "input_audio_buffer.append", "audio": audio})
                ended = time.time()
                connection.send({"type": "input_audio_buffer.commit"})

                # Wait for the words (other news from OpenAI is skipped)
                for event in connection:
                    # The words, or the reason there are none
                    if event.type == "conversation.item.input_audio_transcription.completed":
                        self.words = (event.transcript or "").strip()
                        log.info("OpenAI heard it live, %.1f s after you stopped", time.time() - ended)
                        self.done.set()  # John goes on now: closing the connection can take OpenAI a second or two
                        return
                    elif event.type == "error" or event.type.endswith("failed"):
                        raise RuntimeError(getattr(event, "error", None) or event.type)
        except queue.Empty:
            pass  # Never used: nothing to say
        except Exception as error:
            log.warning("OpenAI couldn't hear it live (%s)", error)
        finally:
            self.done.set()

# 16 kHz samples stretched to the 24 kHz live hearing takes
def to_live_rate(frame):
    samples = numpy.array(frame, dtype=numpy.float32)
    places = numpy.arange(0, len(samples), SAMPLE_RATE / LIVE_SAMPLE_RATE)
    return numpy.interp(places, numpy.arange(len(samples)), samples).astype(numpy.int16)

# The samples as a mono 16 kHz WAV file in memory
def wav_bytes(samples):
    buffer = io.BytesIO()

    # 16-bit samples, one channel
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(numpy.array(samples, dtype=numpy.int16).tobytes())
    return buffer.getvalue()

# True if faster-whisper is installed (everywhere but the Tinker Board)
def has_whisper():
    # Only importing it tells
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False

# True if local_hearing asks for Vosk on this computer even though Whisper is installed (a PC standing in for the board)
def vosk_chosen(settings):
    return str(settings.get("local_hearing", "")).strip().lower() == "vosk"

# The speech-to-text John uses for whole requests, from the speech_to_text setting ("whisper", "vosk" or "openai");
# "openai" needs OPENAI_API_KEY in .env and uses Vosk without it
def load_speech_to_text(settings, secrets=None):
    choice = settings.get("speech_to_text", "whisper")
    vosk_model = settings.get("vosk_model") or DEFAULT_VOSK_MODEL

    # The cloud (with Whisper to fall back on, or Vosk where Whisper isn't installed), Vosk on the board, or Whisper
    # everywhere else
    if choice == "openai" and (secrets or {}).get("OPENAI_API_KEY"):
        model_name = settings.get("openai_speech_model") or DEFAULT_OPENAI_MODEL
        live_model = settings.get("openai_live_model", DEFAULT_LIVE_MODEL) or ""
        local = settings.get("demo") or (has_whisper() and not vosk_chosen(settings))
        fallback = WhisperText(settings.get("whisper_model", "base.en")) if local else VoskText(vosk_model)
        return OpenAIText(model_name, secrets["OPENAI_API_KEY"], fallback, live_model)
    elif settings.get("demo"):
        log.warning("The demo has no OPENAI_API_KEY in .env, so John hears with Whisper on the laptop")
        return WhisperText(settings.get("whisper_model", "base.en"))
    elif choice in ("openai", "vosk"):
        # Without a key the cloud can't be used
        if choice == "openai":
            log.warning("speech_to_text is \"openai\" but .env has no OPENAI_API_KEY, so John hears with Vosk")
        return VoskText(vosk_model)
    return WhisperText(settings.get("whisper_model", "small.en"))

# The speech-to-text for checking short phrases for "Hey John": a tiny Whisper model on a PC or a Pi; Vosk is quick
# enough to use the same model for both, so that one is passed back. With OpenAI, "Hey John" is still listened for on
# this computer, so only what's said after it goes to the cloud.
def load_wake_speech_to_text(settings, main):
    local = main.fallback if isinstance(main, OpenAIText) else main

    # Whisper needs its tiny model for speed (also in the laptop demo); Vosk is already quick
    if isinstance(local, WhisperText) or settings.get("demo"):
        return WhisperText(settings.get("john_wake_whisper", "tiny.en"))
    return local

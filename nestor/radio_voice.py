# John's 1920s wireless voice: the same words, said a little brisker and brighter, then played through an old radio
# set (a thin small speaker with a nasal middle, an old broadcast compressor, valve grit, a faint boxy echo and a soft
# bed of static under his words). Everything Nestor says goes through it while it's on; Claude Desktop switches it off
# and on (remembered through restarts). It's made beside his normal voice and only used when it's ready in time, so
# he's never silent: any failure, or more than a second's wait, and that line goes out in his normal voice.
import hashlib
import logging
import os
import threading
import numpy
from scipy import signal
from nestor import tts
from nestor.config import CACHE_DIR
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json

# The audio library, loaded once (without it the radio voice can't be made, and his normal voice is used)
try:
    import soundfile
except ImportError:
    soundfile = None
STYLE_PATH = os.path.join(DATA_DIR, "voice_style.json")  # {"style": "radio" or "normal"}
RADIO_RATE = "+10%"  # brisker than his normal pace
RADIO_PITCH = "+8Hz"  # and a little brighter
RADIO_VERSION = "1"  # part of each radio file's name, so a changed sound makes new files
BAND = (400, 3000, 3)  # the small speaker's lowest and highest frequencies (Hz), and how steeply it cuts
NOSE = (1500, 1.2, 5)  # the nasal middle: where (Hz), how wide (Q) and how much (dB)
RATIO = 4  # the compressor's ratio
DRIVE = 2.4  # how hard the valves are pushed (grit)
BOX = ((0.007, 0.35), (0.013, 0.25), (0.019, 0.18), (0.029, 0.12))  # the box's close echoes: (seconds, strength)
BOX_WET = 0.14  # how much of the box is heard
STATIC_DB = -30  # the static under his words, in dB under his voice
LOUDER_DB = 3  # turned up to sound as loud as his full voice does
LEAD_SECONDS = 0.03  # the quiet kept before his first word
TAIL_SECONDS = 0.15  # and after his last
EXTRA_SECONDS = 1.0  # the longest he waits for the radio version once his normal voice is ready
log = logging.getLogger(__name__)

# The voice he's using: "radio" (the default) or "normal"
def style():
    return "normal" if read_json(STYLE_PATH, {}).get("style") == "normal" else "radio"

# Switch his voice to "radio" or "normal" (remembered through restarts)
def set_style(wanted):
    write_json(STYLE_PATH, {"style": "normal" if wanted == "normal" else "radio"})

# The cache's file name for a line's radio version
def radio_name(text, voice):
    key = hashlib.sha1(f"radio{RADIO_VERSION}|{voice}|{RADIO_RATE}|{RADIO_PITCH}|{text}".encode("utf-8")).hexdigest()
    return f"speech-radio-{key[:16]}.mp3"

# The loudness of a sound (its RMS)
def loudness(audio):
    return float(numpy.sqrt(numpy.mean(audio ** 2))) or 1e-9

# Play a voice through the old set: the small speaker, the compressor, the valves and the box
def old_set(audio, rate):
    low, high, order = BAND
    where, width, gain = NOSE
    shaped = signal.sosfilt(signal.butter(order, [low, high], btype="bandpass", fs=rate, output="sos"), audio)
    peak_b, peak_a = signal.iirpeak(where, width, fs=rate)
    shaped = shaped + (10 ** (gain / 20) - 1) * signal.lfilter(peak_b, peak_a, shaped)
    smooth = 1 - numpy.exp(-1 / (0.012 * rate))
    envelope = numpy.sqrt(signal.lfilter([smooth], [1, smooth - 1], shaped ** 2)) + 1e-9
    threshold = loudness(shaped) * 0.8
    shaped = shaped * numpy.where(envelope > threshold, (envelope / threshold) ** (1 / RATIO - 1), 1.0)
    shaped = numpy.tanh(shaped / (numpy.max(numpy.abs(shaped)) or 1) * DRIVE) / numpy.tanh(DRIVE)
    echo = numpy.zeros(len(shaped))

    # Each close echo off the box's walls
    for seconds, strength in BOX:
        start = int(seconds * rate)
        echo[start:] += shaped[:len(shaped) - start] * strength
    return shaped + echo * BOX_WET / BOX[0][1]

# A soft bed of hiss and the odd crackle, through the same small speaker, at a loudness
def static(length, rate, level):
    random = numpy.random.default_rng()
    noise = random.standard_normal(length)
    pops = random.integers(0, length, max(1, int(4 * length / rate)))
    noise[pops] += random.uniform(-6, 6, len(pops))
    bed = signal.sosfilt(signal.butter(2, [600, 4500], btype="bandpass", fs=rate, output="sos"), noise)
    return bed / loudness(bed) * level

# Make a line's radio version (or reuse it from the cache) and return its file name: his words brisker and brighter
# from the voice service, trimmed to just before his first word and just after his last, through the old set, with the
# static under them, as loud as his full voice sounds
def make_radio(text, voice):
    file_name = radio_name(text, voice)
    path = os.path.join(CACHE_DIR, file_name)

    # Made before: use it (and nothing can be made without the audio library)
    if os.path.exists(path):
        os.utime(path)  # Mark as recently used so the cleanup keeps it
        return file_name
    elif not soundfile:
        raise ValueError("the soundfile package isn't installed")
    audio, rate = soundfile.read(os.path.join(CACHE_DIR, tts.make_speech(text, voice, RADIO_RATE, RADIO_PITCH)),
                                 dtype="float64")
    audio = audio if audio.ndim == 1 else audio.mean(axis=1)
    heard = numpy.flatnonzero(numpy.abs(audio) > 0.01)

    # Nothing to hear means nothing to make
    if not len(heard):
        raise ValueError("the voice service sent silence")
    audio = audio[max(0, heard[0] - int(LEAD_SECONDS * rate)):heard[-1] + int(TAIL_SECONDS * rate)]
    target = loudness(audio) * 10 ** (LOUDER_DB / 20)
    shaped = old_set(audio, rate)
    shaped = shaped * target / loudness(shaped)
    shaped = shaped + static(len(shaped), rate, target * 10 ** (STATIC_DB / 20))
    shaped = 0.97 * numpy.tanh(shaped / 0.97)  # the loudest moments are rounded off rather than clipped
    partial = path + ".part"
    soundfile.write(partial, shaped.astype("float32"), rate, format="MP3")
    os.replace(partial, path)  # Only a complete file gets the real name
    return file_name

# The speech file for a line in the voice he's using: the radio version while it's on and ready within a second of his
# normal voice (made side by side); otherwise, or if it fails, his normal voice, so he's never silent
def speech(text, voice, rate, pitch):
    # His normal voice is used as it always was
    if style() != "radio":
        return tts.make_speech(text, voice, rate, pitch)
    made = {}

    # The radio version is made in the background
    def make():
        # Any failure is kept and his normal voice is used
        try:
            made["file"] = make_radio(text, voice)
        except Exception as error:
            made["error"] = error
    worker = threading.Thread(target=make, name="radio-voice", daemon=True)
    worker.start()

    # His normal voice is made meanwhile, as the fallback
    try:
        normal = tts.make_speech(text, voice, rate, pitch)
    except Exception as error:
        normal, problem = None, error
    worker.join(EXTRA_SECONDS if normal else None)

    # The radio version when it's ready, his normal voice otherwise
    if made.get("file"):
        return made["file"]
    elif normal:
        log.info("Normal voice for %r: %s", text[:60], made.get("error") or "the radio version took too long")
        return normal
    raise problem

# Seconds into a line's speech file until its last word ends: a radio version is trimmed to just after its last word,
# so its own length tells; his normal voice asks the voice service (0 when it can't say)
def length(file_name, text, voice, rate, pitch):
    # The radio version's own length, less the quiet after its last word
    if file_name.startswith("speech-radio-") and soundfile:
        return max(0.0, soundfile.info(os.path.join(CACHE_DIR, file_name)).duration - TAIL_SECONDS)
    return tts.speech_length(text, voice, rate, pitch)

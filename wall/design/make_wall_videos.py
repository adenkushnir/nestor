# Makes short looping videos for the wall's home screen with Google's video model, within the wall's spending cap:
# the rooftop scene's clouds moving and the hare moving in place, so the wall can play them as patches
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image
SPENDING_CAP = 45.00  # dollars, shared with make_wall_scenes.py through the same ledger (raised to 30, 35, then 45)
GUESS_PER_SECOND = 0.07  # 720p video, as Google's model page puts it; check AI Studio's usage page for the real one
MODEL = "gemini-omni-1.2-flash"  # the model the office's clips were made with
API = "https://generativelanguage.googleapis.com/v1beta"
SECONDS = 8  # a clip between two frames can be 3 to 10 seconds
VIDEO_SIZE = (1280, 720)  # 16:9, the shape the model makes at 720p
WALL_WIDTH = 800  # the wall shows a scene picture 800 px wide...
WALL_TOP = 28  # ...moved up this far (index.html's .scene), so the video starts at the screen's top edge
HARE_HEIGHT = 640  # how tall the hare stands in his video, on a white frame
WAIT_SECONDS = 900  # the longest to wait for one clip
OUT_FOLDER = Path(__file__).resolve().parents[2] / "data" / "wall-scenes"
VIDEO_FOLDER = OUT_FOLDER / "video"
LEDGER = OUT_FOLDER / "ledger.json"
SCENE_STILL = (
    "The camera is locked off on a tripod: no camera movement at all, no zoom, no pan, no cuts. The rooftop, the "
    "white pergola, the pool, the white planters, the glass railing, the glass city and the framing stay exactly as "
    "in the picture, in the same glossy stylised 3D look and the same light. The glass towers of the city stay "
    "perfectly still. No people, animals, birds, aircraft, text or anything new appear. The clip ends exactly as it "
    "started, so it can loop."
)
HARE_STILL = (
    "The camera is locked off: no camera movement, no zoom, no pan, no cuts. The background stays plain pure white "
    "the whole time, with no floor, no shadow and nothing else in it; no rain, snow or anything else falls or appears. "
    "He stays the same character in the same polished stylised 3D look, in exactly the same clothes, at the same size "
    "and place in the frame, and anything he holds stays in his hand. His eyes keep exactly the colour and glow they "
    "have in the picture. No text. The clip ends in exactly the pose it started in."
)
OUTFITS = {  # how each of his outfits is said in a clip's words
    "": "in his light grey suit, white shirt and dark tie",
    "sun": "in his light grey suit and dark sunglasses",
    "umbrella": "in his light grey suit, holding an open black umbrella over his head",
    "snow": "in his long black overcoat and scarf over his grey suit",
    "fog": "in his light beige trench coat over his grey suit"
}
PLANTED = "His feet stay planted exactly where they are and his mouth stays closed. "
ACTIONS = {  # what the hare does in each kind of clip, calm and small since he's tiny on the wall
    "idle": "stands relaxed, cool and unhurried: he breathes slowly, blinks once, his long ears twitch and one turns "
            "a little, he glances off to one side and back, and he shifts his weight very slightly. " + PLANTED +
            "Very little moves. ",
    "walk": "walks to the right at an easy, cool, unhurried pace, but on the spot, as if on a treadmill: his body "
            "stays in the same place in the frame while his legs take smooth, even strides, one leg swinging forward "
            "past the other with every step, his arms swing gently and his long ears bob a little. He keeps facing "
            "right and keeps walking the whole time, in a steady cycle that loops. ",
    "watch": "stands checking the wristwatch on his raised wrist, unimpressed: he looks at it, taps its face once "
             "with a finger, blinks and his ears twitch, and his wrist stays up the whole time. " + PLANTED,
    "tie": "stands straightening the knot of his tie: his fingers give it small, neat tugs, his chin lifts a little "
           "and his ears twitch. " + PLANTED,
    "look": "stands turned away, looking back over his shoulder into the distance: he breathes slowly, blinks, his "
            "long ears turn a little toward something far off and his gaze drifts slowly and comes back. " + PLANTED,
    "listening": "stands listening closely to someone: his long ears prick up and turn attentively, he tilts his head "
                 "a little, blinks once and gives a small nod. " + PLANTED,
    "thinking": "stands thinking with his hand at his chin: he breathes slowly, his eyes drift up and to the side, his "
                "ears twitch and his finger taps his chin once or twice. " + PLANTED,
    "ears": "stands relaxed and plays with his ears: one long ear flops down and he flicks it back up, then both ears "
            "swivel around and twitch, and he blinks. " + PLANTED,
    "stretch": "stands and has a big lazy stretch: he raises both arms high over his head and gives a wide, slow yawn, "
               "then lowers his arms back exactly as they were and closes his mouth. His feet stay planted exactly "
               "where they are. ",
    "bounce": "stands carefree, rocking gently up onto his toes and back down onto his heels a few times in an easy "
              "rhythm, whistling softly through pursed lips, his ears bobbing a little. His feet stay in the same "
              "place. ",
    "around": "stands looking around, curious: he slowly turns his head to look off to one side, then across to the "
              "other side, his ears turning with his gaze, blinks, and turns his head back to the front. " + PLANTED,
    "sky": "stands looking up at the sky: he tips his head back and gazes up, raising one hand to shade his eyes, his "
           "ears tilting back, then he lowers his hand and looks ahead again. " + PLANTED,
    "shiver": "stands shivering in the cold: he hunches his shoulders, takes his hands out of his coat pockets, rubs "
              "them together quickly and blows into them, shivers, then puts them back in his pockets. His feet stay "
              "planted exactly where they are. ",
    "sit": "sits on the white ledge, awake and relaxed: he swings his dangling feet gently back and forth, breathes "
           "slowly, blinks, his ears twitch and he glances around. His mouth stays closed, and the ledge stays "
           "completely still. ",
    "dozing": "sits dozing on the white ledge with his eyes closed: he breathes slowly and deeply, his head sinks a "
              "little and comes back, and a long ear twitches in his sleep. His eyes and mouth stay closed, and the "
              "ledge stays completely still. "
}
JOHN = [  # every hare clip: its name, the picture it starts from, his outfit and what he does (one per wall pose)
    ("hare-idle", "hare.png", "", "idle"),
    ("hare-walk", "hare-walk-1.png", "", "walk"),
    ("hare-sunglasses", "hare-sunglasses.png", "sun", "idle"),
    ("hare-umbrella", "hare-umbrella.png", "umbrella", "idle"),
    ("hare-snow", "hare-snow.png", "snow", "idle"),
    ("hare-fog", "hare-fog.png", "fog", "idle"),
    ("hare-sun-walk", "hare-sun-walk.png", "sun", "walk"),
    ("hare-watch", "hare-watch.png", "", "watch"),
    ("hare-tie", "hare-tie.png", "", "tie"),
    ("hare-look", "hare-look.png", "", "look"),
    ("hare-sun-watch", "hare-sun-watch.png", "sun", "watch"),
    ("hare-sun-tie", "hare-sun-tie.png", "sun", "tie"),
    ("hare-sun-look", "hare-sun-look.png", "sun", "look"),
    ("hare-umbrella-watch", "hare-umbrella-watch.png", "umbrella", "watch"),
    ("hare-snow-watch", "hare-snow-watch.png", "snow", "watch"),
    ("hare-fog-watch", "hare-fog-watch.png", "fog", "watch"),
    ("hare-listening", "hare-listening.png", "", "listening"),
    ("hare-thinking", "hare-thinking.png", "", "thinking"),
    ("hare-sun-listening", "hare-sun-listening.png", "sun", "listening"),
    ("hare-sun-thinking", "hare-sun-thinking.png", "sun", "thinking"),
    ("hare-umbrella-listening", "hare-umbrella-listening.png", "umbrella", "listening"),
    ("hare-umbrella-thinking", "hare-umbrella-thinking.png", "umbrella", "thinking"),
    ("hare-snow-listening", "hare-snow-listening.png", "snow", "listening"),
    ("hare-snow-thinking", "hare-snow-thinking.png", "snow", "thinking"),
    ("hare-fog-listening", "hare-fog-listening.png", "fog", "listening"),
    ("hare-fog-thinking", "hare-fog-thinking.png", "fog", "thinking"),
    ("hare-dozing", "hare-dozing.png", "", "dozing"),
    ("hare-dozing-umbrella", "hare-dozing-umbrella.png", "umbrella", "dozing"),
    ("hare-dozing-snow", "hare-dozing-snow.png", "snow", "dozing"),
    ("hare-dozing-fog", "hare-dozing-fog.png", "fog", "dozing")
]
IDLE_MOVES = ["ears", "stretch", "bounce", "around", "sky"]  # Round 16: his idle moves, in his suit and sunglasses
IDLE_CLIPS = [f"hare-{dress}{move}" for move in IDLE_MOVES for dress in ["", "sun-"]] + [
    "hare-snow-shiver", "hare-sit", "hare-sun-sit"]
JOHN += [(f"hare-{dress}{move}", "hare-sunglasses.png" if dress else "hare.png", dress.strip("-"), move)
         for move in IDLE_MOVES for dress in ["", "sun-"]]
JOHN += [("hare-snow-shiver", "hare-snow.png", "snow", "shiver"), ("hare-sit", "hare-sit.png", "", "sit"),
         ("hare-sun-sit", "hare-sun-sit.png", "sun", "sit")]
CLIPS = {  # each clip: the picture it starts from (and ends on), how it's framed, and what moves in it
    "scene": ("rooftop-3d-1-midday-partly.png", "wall",
              "Only the sky moves: the big soft white clouds slowly billow and roll in place, their shapes shifting a "
              "little, calm and gentle. Everything below the sky stays completely still, like a photograph: the "
              "trees, the shrubs, the grass and the pool's water don't move at all. ")
}

# Add the hare's clips, each worded from his outfit and action
for name, source, dress, action in JOHN:
    CLIPS[name] = (source, "hare", f"The hare {OUTFITS[dress]} {ACTIONS[action]}")

# Read what has been spent so far (the pictures and the videos share it)
def load_ledger():
    # No ledger yet means nothing spent
    if not LEDGER.exists():
        return {"spent": 0.0, "pictures": []}
    return json.loads(LEDGER.read_text(encoding="utf-8"))

# The part of a scene picture the wall shows, from the screen's top edge down, cut to 16:9 at the video's size
def wall_frame(picture):
    scale = picture.width / WALL_WIDTH
    top = round(WALL_TOP * scale)
    height = round(picture.width * VIDEO_SIZE[1] / VIDEO_SIZE[0])
    return picture.crop((0, top, picture.width, top + height)).resize(VIDEO_SIZE, Image.LANCZOS)

# The hare standing in the middle of a white 16:9 frame, a little smaller than the frame so his ears stay inside
def hare_frame(picture):
    width = round(picture.width * HARE_HEIGHT / picture.height)
    hare = picture.resize((width, HARE_HEIGHT), Image.LANCZOS)
    frame = Image.new("RGB", VIDEO_SIZE, (255, 255, 255))
    frame.paste(hare, ((VIDEO_SIZE[0] - width) // 2, (VIDEO_SIZE[1] - HARE_HEIGHT) // 2))
    return frame

# A clip's first frame as base64 PNG (kept next to the videos too, to compare with them later)
def first_frame(name):
    source, framing = CLIPS[name][:2]
    picture = Image.open(OUT_FOLDER / source).convert("RGB")
    frame = wall_frame(picture) if framing == "wall" else hare_frame(picture)
    frame.save(VIDEO_FOLDER / f"start-{name}.png")
    held = io.BytesIO()
    frame.save(held, "PNG")
    return base64.b64encode(held.getvalue()).decode("ascii")

# The next free file for a clip, so a second try doesn't replace the first: wall-scene-1.mp4, -2, ...
def next_file(name):
    number = 1

    # Count up past the tries that exist
    while (VIDEO_FOLDER / f"wall-{name}-{number}.mp4").exists():
        number += 1
    return VIDEO_FOLDER / f"wall-{name}-{number}.mp4"

# Ask Google's API something with the key in a header (never in the address); returns the reply read as JSON
def ask_google(path, body=None):
    request = urllib.request.Request(f"{API}/{path}", data=json.dumps(body).encode("utf-8") if body else None,
                                     headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"],
                                              "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as reply:
        return json.loads(reply.read())

# Find the first video in a reply, wherever it sits: a part with "type": "video" and its "data"
def find_video(part):
    # A video part itself, or something that may hold one
    if isinstance(part, dict):
        # This is it
        if part.get("type") == "video" and part.get("data"):
            return part["data"]
        part = list(part.values())

    # Look inside lists (and a dict's values)
    if isinstance(part, list):
        # Each thing inside
        for inner in part:
            found = find_video(inner)

            # The first one wins
            if found:
                return found
    return None

# A reply with its long data cut short, for keeping as a file to look at
def trimmed(part):
    # Keep the shape, shorten long text
    if isinstance(part, dict):
        return {key: trimmed(value) for key, value in part.items()}
    elif isinstance(part, list):
        return [trimmed(value) for value in part]
    elif isinstance(part, str) and len(part) > 400:
        return f"{part[:80]}... ({len(part)} characters)"
    return part

# List the models this key can use that have to do with video (costs nothing)
def list_models():
    models = ask_google("models?pageSize=1000").get("models", [])

    # Every model whose name says video
    for model in models:
        # Only the video ones
        if any(word in model.get("name", "").lower() for word in ("veo", "omni", "video", "genie")):
            print(model["name"], model.get("supportedGenerationMethods") or model.get("supportedActions") or "")
    print(f"({len(models)} models in all)")

# Make one clip and save it; returns the saved file, or None if it wasn't made
def make_clip(ledger, name, loop):
    source, framing, action = CLIPS[name]
    cost = SECONDS * GUESS_PER_SECOND

    # A missing picture, or one clip too many for the cap, is skipped
    if not (OUT_FOLDER / source).exists():
        print(f"  Skipped {name}: {source} isn't in {OUT_FOLDER}")
        return None
    elif ledger["spent"] + cost > SPENDING_CAP:
        print(f"  Skipped {name}: it would pass the ${SPENDING_CAP:.2f} cap.")
        return None
    still = {"type": "image", "data": first_frame(name), "mime_type": "image/png"}
    frames = [still, still] if loop else [still]  # the first frame and, for a loop, the same picture as the last
    words = action + (SCENE_STILL if framing == "wall" else HARE_STILL)
    body = {"model": MODEL, "input": frames + [{"type": "text", "text": words}],
            "response_format": {"type": "video", "duration": f"{SECONDS}s", "aspect_ratio": "16:9",
                                "resolution": "720p"}}
    print(f"  Making {name} ({SECONDS} seconds, about ${cost:.2f}); this takes a few minutes...")

    # Google's refusal is shown as it is, and nothing is counted as spent
    try:
        reply = ask_google("interactions", body)
    except urllib.error.HTTPError as problem:
        print(f"  {name} wasn't made: Google said {problem.code}: {problem.read().decode('utf-8', 'replace')[:600]}")

        # Google's own spending cap was reached, so every clip after this one would fail too
        if problem.code == 429:
            print("Stopping: raise the project's spend cap in AI Studio (or wait), then run this again.")
            sys.exit(1)
        return None
    except (urllib.error.URLError, TimeoutError) as problem:
        print(f"  {name} wasn't made: couldn't reach Google ({problem})")
        return None
    ledger["spent"] += cost  # an answer came back, so it may have been charged even if there's no video in it
    LEDGER.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    (VIDEO_FOLDER / f"reply-{name}.json").write_text(json.dumps(trimmed(reply), indent=2), encoding="utf-8")
    video = find_video(reply)

    # An answer without a video: its shape is kept for a look
    if not video:
        print(f"  {name}: Google answered without a video; see reply-{name}.json in {VIDEO_FOLDER}")
        return None
    target = next_file(name)
    target.write_bytes(base64.b64decode(video))
    ledger.setdefault("videos", []).append(target.stem)
    LEDGER.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    print(f"  Saved {target.name}: about ${cost:.2f} (total ${ledger['spent']:.2f} of ${SPENDING_CAP:.2f})")
    return target

# Run what was asked for: "plan" (the default) says what "john" would make, "models" lists the video models, a clip's
# name makes that clip, "tests" makes the three test clips and "john" makes every hare clip not made yet; add "noloop"
# to let a clip end differently than it started
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    loop = "noloop" not in sys.argv[2:]
    wanted = {name: [name] for name in CLIPS}
    waiting = [name for name, *_ in JOHN if not (VIDEO_FOLDER / f"wall-{name}-1.mp4").exists()]
    idle_waiting = [name for name in IDLE_CLIPS if not (VIDEO_FOLDER / f"wall-{name}-1.mp4").exists()]
    wanted.update({"tests": ["scene", "hare-idle", "hare-walk"], "john": waiting, "plan": idle_waiting,
                   "idle": idle_waiting})
    ledger = load_ledger()

    # Unknown modes get the list
    if mode not in wanted and mode != "models":
        print(f"Modes: plan (says what idle would make; no key needed), models (lists video models), "
              f"{', '.join(CLIPS)}, tests (the three test clips), john (every hare clip not made yet), idle (his idle "
              "moves not made yet). Add noloop to let a clip end in a different pose.")
        sys.exit(1)

    # The plan needs no key and makes nothing
    if mode == "plan":
        cost = len(wanted[mode]) * SECONDS * GUESS_PER_SECOND
        print(f"Model {MODEL}, {SECONDS} seconds each at {VIDEO_SIZE[0]}x{VIDEO_SIZE[1]}.")
        print(f"Would make: {', '.join(wanted[mode])}: about ${cost:.2f}. Spent so far ${ledger['spent']:.2f} of "
              f"${SPENDING_CAP:.2f}.")
        return

    # Everything else talks to Google
    if not os.environ.get("GEMINI_API_KEY"):
        print("Set GEMINI_API_KEY first (see the command Claude gave you).")
        sys.exit(1)

    # The model list costs nothing
    if mode == "models":
        list_models()
        return
    VIDEO_FOLDER.mkdir(parents=True, exist_ok=True)

    # Each clip asked for
    for name in wanted[mode]:
        make_clip(ledger, name, loop)
    print(f"Done. Spent about ${ledger['spent']:.2f} of ${SPENDING_CAP:.2f}. Videos are in {VIDEO_FOLDER}")

# Run only when started as a script
if __name__ == "__main__":
    main()

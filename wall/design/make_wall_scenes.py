# Makes the wall display's rooftop scene pictures with Google's image model, within a spending cap
import base64
import json
import os
import sys
from pathlib import Path
SPENDING_CAP = 45.00  # dollars, across every run (raised to 15 for the hare's poses, then 20, 30, 35 for video, 45)
GUESS_PER_PICTURE = 0.15  # Google doesn't report a price; check AI Studio's usage page for the real one
MODEL = "gemini-nano-banana-2.1"
ASPECT = "3:2"  # cropped to the screen's 5:3 later
SIZE = "2K"
TRIES = 2  # versions of each picture
OUT_FOLDER = Path(__file__).resolve().parents[2] / "data" / "wall-scenes"
LEDGER = OUT_FOLDER / "ledger.json"
SCENE = (
    "A green rooftop garden terrace high above a gleaming eco-futuristic glass city, in the Frutiger Aero style of the "
    "late 2000s: bright, clean, optimistic, sky blue, aqua and fresh leaf green. Lush grass, round trees in white "
    "planters, a small turquoise pool and a white pergola, with a glass railing along the edge of the roof and glass "
    "towers beyond it. Wide landscape view. Put the main detail (the trees, pergola and pool) in the middle of the "
    "left half of the picture. Keep the right third simple and calm (open sky over the far city), and keep the bottom "
    "quarter calm (plain terrace floor or grass), because information panels will cover those parts. Midday light, "
    "big soft clouds. No text, no logos, no watermark, no people, no animals, no user interface."
)
STYLES = {
    "photo": "Photorealistic, like a high-end photograph: crisp detail, high dynamic range, real materials and "
             "reflections in the glass.",
    "3d": "A glossy stylised 3D render: soft rounded shapes, smooth plastic and glass materials, gentle global "
          "lighting, like a premium animated film or a 2000s tech demo; toy-like but clean and detailed.",
    "painted": "A soft painterly digital illustration: gentle visible brush texture, simplified shapes, calm and "
               "airy, like concept art for an animated film."
}
MASTER = "rooftop-3d-1"  # Aden's pick in Round 3
SPOT_EDIT = (
    "Edit this picture. Keep everything else exactly the same: the glossy 3D style, the camera, the light, the sky, "
    "the city, the pergola, the pool, the railing and the colours. Only change one thing: make an open, clear patch "
    "of smooth green lawn centred about 48% of the way across and 55% of the way down the picture, about a fifth of "
    "the picture wide, with nothing standing on it, so a small character can stand there later. Move or remove any "
    "tree, planter or bush that is in that spot. No text, no people, no animals."
)
RELIGHTS = {  # the same lights as Datebook's scenes (the master is midday)
    "morning": "early morning: soft golden sunlight from a low sun on the left, a peach-coloured horizon, gentle long "
               "shadows, fresh dewy air",
    "golden": "late-afternoon golden hour: warm golden light from a lower sun on the right, a slightly warmer sky, longer "
              "shadows",
    "sunset": "sunset: a pink, orange and violet sky, the sun low on the right near the horizon, warm golden light on the "
              "clouds, soft purple shadows",
    "bluehour": "blue hour just after sunset: a deep blue and soft violet sky with a last pink glow at the horizon, calm "
                "and cool, the city's windows starting to glow",
    "night": "a clear night: a deep navy sky with a few stars and soft moonlight, the city's windows and the pool's "
             "lights glowing warmly and reflected, darker overall but still clear and beautiful"
}
RELIGHT_PROMPT = (
    "Edit this picture. Keep the exact same composition, camera position, framing and every object unchanged: the "
    "same towers, railing, pergola, pool, trees, lawn and cloud shapes in the same places. Only change the lighting, "
    "the colours of the sky and the time of day to {light}. The same glossy stylised 3D Frutiger Aero style."
)
WEATHERS = {  # B uses overcast and snow; C uses all six (the page draws falling rain, snow and fog on top)
    "overcast": "fully overcast: a flat grey cloud cover hides the sky, soft shadowless light, colours a little duller",
    "snow": "after a snowfall: a soft white layer of snow on the lawn, the trees, the planters, the pergola and the "
            "railing, the pool's edges iced over, a pale snowy sky",
    "partly": "partly cloudy: big clouds drifting across the sky and covering part of it, patches of cloud shade on "
              "the terrace",
    "wet": "rainy: the terrace floor and the railing wet and shiny with puddles and reflections, rain-darkened "
           "grass and trees, a low grey sky (no falling rain, it is added later)",
    "storm": "a thunderstorm: a dark, dramatic stormy sky with heavy clouds, the ground soaking wet, the trees leaning "
             "in a strong wind (no lightning or falling rain, they are added later)",
    "fog": "foggy: thick soft fog hides the far city, the near terrace still clear, damp still air"
}
WEATHER_PROMPT = (
    "Edit this picture. Keep the exact same composition, camera position, framing, time of day and every object in "
    "the same place. Only change the weather to {weather}. {keep_light}The same glossy stylised 3D Frutiger Aero style."
)
KEEP_LIGHT = {  # said for each light so the weather never changes the time of day
    "midday": "",
    "morning": "It must stay early morning, with the same low golden morning light as the picture now; never change "
               "the time of day. ",
    "golden": "It must stay late-afternoon golden hour, with the same warm low sunlight as the picture now; never "
              "change the time of day. ",
    "sunset": "It must stay sunset, with the same pink, orange and violet glow as the picture now, even through the "
              "clouds; never change the time of day. ",
    "bluehour": "It must stay blue hour: the same deep blue dusk as the picture now, with the city's windows glowing; "
                "never turn it into daytime. ",
    "night": "It must stay night: a dark night sky, the city's windows and the pool's lights glowing, as dark as the "
             "picture is now; never turn it into daytime. "
}
CHARACTER_SHEETS = {  # eight candidate characters per picture, listed left to right, top row then bottom row
    "ai": ["a slim android in a sharp charcoal suit with an open collar, a glossy black visor for a face with two "
           "LED eyes", "a sleek white-and-chrome android in a slim navy suit, a smooth face with two LED eyes",
           "a sleek floating drone with no suit, a glossy shell and two LED eyes", "a tall slim hovering machine with "
           "no suit, smooth glass and white panels, two LED eyes", "a robotic raven made of glossy black panels in a "
           "slim suit, LED eyes", "a robotic fox made of white and copper panels in a slim suit, LED eyes",
           "a robotic duck made of white and teal panels in a slim suit, LED eyes", "a robotic cat made of glossy "
           "graphite panels in a slim suit, LED eyes"],
    "animals": ["a raven in a sharp black suit", "a mallard duck in a slim grey suit", "a red fox in a slim navy suit",
                "a black cat in a charcoal suit", "a barn owl in a tan suit", "an otter in a slim olive suit",
                "a brown hedgehog with sleek swept-back quills in a slim suit", "a hare in a light grey suit"]
}
CHARACTER_PROMPT = (
    "A character design sheet of eight original characters in a polished stylised 3D style, like a premium animated "
    "film for adults: sleek, cool and a little dry-witted, with grown-up proportions. Not cute, not chibi, no big "
    "heads, no baby faces. Animals stand upright on two legs and wear sharp, modern, tailored suits, and their eyes "
    "glow softly like LEDs. Each character stands alone, full body, facing the viewer with a confident, deadpan "
    "expression, evenly spaced in two rows of four with plenty of empty space between them, on a plain flat pure "
    "white background with no shadows and no ground. Left to right, top row: {top}. Bottom row: {bottom}. No text, "
    "no labels, no numbers, no logos, no existing or famous characters."
)
HARE = "hare.png"  # the picked hare from the animals sheet, on white
POSES = {  # each pose of the hare, with the colour his LED eyes glow in it (Round 8: they show John's state)
    "walk-1": ("walking to the right, seen from the side, mid-stride with his left leg forward and right arm swinging "
               "forward", "soft aqua"),
    "walk-2": ("walking to the right, seen from the side, legs passing each other under him, arms by his sides",
               "soft aqua"),
    "walk-3": ("walking to the right, seen from the side, mid-stride with his right leg forward and left arm swinging "
               "forward", "soft aqua"),
    "watch": ("standing, raising his left wrist to glance at his wristwatch with a bored look", "soft aqua"),
    "tie": ("standing, straightening his tie with one hand, a little vain and pleased with himself", "soft aqua"),
    "look": ("standing turned three-quarters away, one hand in his pocket, looking out into the distance over his "
             "shoulder", "soft aqua"),
    "umbrella": ("standing, holding a slim black umbrella open over his head and ears, unimpressed by the rain",
                 "soft aqua"),
    "sunglasses": ("standing with one hand in his pocket, wearing dark sunglasses, cool and relaxed", "soft aqua"),
    "snow": ("standing, wearing a long charcoal overcoat over the suit and a dark scarf, hands in the coat pockets",
             "soft aqua"),
    "fog": ("standing hunched against the cold with his jacket collar turned up and both hands deep in his trouser "
            "pockets, unimpressed", "soft aqua"),
    "listening": ("standing alert with his ears straight up and his head tilted slightly, listening closely",
                  "bright aqua"),
    "thinking": ("standing with one hand on his chin, thinking, eyes looking up", "warm amber"),
    "dozing": ("sitting on a low ledge, slumped and relaxed, dozing with his eyes nearly closed", "very faint aqua")
}
SUNGLASSES = "he now wears dark sunglasses; keep his pose exactly the same"
OUTFIT_POSES = {  # Round 9: the right outfit in every action, each edited from a pose that already has the outfit
    "walk-a": ("walk-1", "the moment between this stride and his legs passing: his left leg still a little forward, "
               "feet closer together, arms swinging less; still walking to the right, seen from the side", "soft aqua"),
    "walk-b": ("walk-2", "the moment just after his legs pass: his right leg starting to swing forward, arms starting to "
               "swing; still walking to the right, seen from the side", "soft aqua"),
    "sun-walk-1": ("walk-1", SUNGLASSES, "soft aqua"),
    "sun-walk-a": ("walk-a", SUNGLASSES, "soft aqua"),
    "sun-walk-2": ("walk-2", SUNGLASSES, "soft aqua"),
    "sun-walk-b": ("walk-b", SUNGLASSES, "soft aqua"),
    "sun-walk-3": ("walk-3", SUNGLASSES, "soft aqua"),
    "sun-watch": ("watch", SUNGLASSES, "soft aqua"),
    "sun-tie": ("tie", SUNGLASSES, "soft aqua"),
    "sun-look": ("look", SUNGLASSES, "soft aqua"),
    "sun-listening": ("listening", SUNGLASSES, "bright aqua"),
    "sun-thinking": ("thinking", SUNGLASSES, "warm amber"),
    "umbrella-listening": ("umbrella", "still holding the open umbrella over his head, he now stands alert with his "
                           "ears pricked up and his head tilted slightly, listening closely", "bright aqua"),
    "umbrella-thinking": ("umbrella", "still holding the open umbrella over his head in one hand, he now has his other "
                          "hand on his chin, thinking, eyes looking up", "warm amber"),
    "snow-listening": ("snow", "still in the same overcoat and scarf, he now stands alert with his ears straight up and "
                       "his head tilted slightly, listening closely", "bright aqua"),
    "snow-thinking": ("snow", "still in the same overcoat and scarf, he now has one hand on his chin, thinking, eyes "
                      "looking up", "warm amber"),
    "fog-listening": ("fog", "still with his collar turned up, he now stands alert with his ears straight up and his "
                      "head tilted slightly, listening closely", "bright aqua"),
    "fog-thinking": ("fog", "still with his collar turned up, he now has one hand on his chin, thinking, eyes looking up",
                     "warm amber"),
    "dozing-umbrella": ("umbrella", "he now sits on a low ledge, slumped and dozing with his eyes nearly closed, the open "
                        "umbrella resting on his shoulder over his head", "very faint aqua"),
    "dozing-snow": ("snow", "still in the same overcoat and scarf, he now sits on a low ledge, slumped and dozing with his "
                    "eyes nearly closed, hands in his coat pockets", "very faint aqua"),
    "dozing-fog": ("fog", "still with his collar turned up, he now sits on a low ledge, slumped and dozing with his eyes "
                   "nearly closed, hands in his pockets", "very faint aqua")
}
TRENCH_POSES = {  # Round 10: fog becomes a light trench coat (replacing the hard-to-see collar-up look)
    "fog": ("stand", "he now wears a belted light beige trench coat over the suit, collar turned up, both hands in the "
            "coat pockets, standing", "soft aqua"),
    "fog-listening": ("fog", "still in the same trench coat, he now stands alert with his ears straight up and his head "
                      "tilted slightly, listening closely", "bright aqua"),
    "fog-thinking": ("fog", "still in the same trench coat, he now has one hand on his chin, thinking, eyes looking up",
                     "warm amber"),
    "dozing-fog": ("fog", "still in the same trench coat, he now sits on a low ledge, slumped and dozing with his eyes "
                   "nearly closed, hands in the coat pockets", "very faint aqua")
}
WALK_CYCLE_PROMPT = (
    "Make a walk-cycle sprite sheet of exactly this character: the same hare, the same light grey suit, shirt and tie, "
    "the same face, fur, ears, proportions and the same polished stylised 3D style, eyes glowing soft aqua like LEDs. "
    "Eight frames side by side in one row, evenly spaced, each one the whole body walking to the right, seen exactly "
    "from the side, all the same size and on the same baseline. Together the eight frames are one complete walk cycle "
    "that loops: his legs clearly alternate and cross each other (the near leg forward in the first half, the far leg "
    "forward in the second half), and his arms swing opposite to his legs. A relaxed, confident stroll. Plain flat pure "
    "white background, no shadow, no ground line, no text, no frame numbers, no borders."
)
WATCH_POSES = {  # Round 15: he taps his watch when a timer or alarm rings, in the outfit he's wearing
    "umbrella-watch": ("umbrella", "still holding the open umbrella over his head in one hand, he now raises his other "
                       "wrist to glance at his wristwatch with a bored, impatient look", "soft aqua"),
    "snow-watch": ("snow", "still in the same overcoat and scarf, he now raises his left wrist to glance at his "
                   "wristwatch with a bored, impatient look", "soft aqua"),
    "fog-watch": ("fog", "still in the same trench coat, he now raises his left wrist to glance at his wristwatch with a "
                  "bored, impatient look", "soft aqua")
}
PICKED_WALK = "hare-walkcycle-2.png"  # Round 11: Aden picked cycle B
SUN_CYCLE_PROMPT = (
    "Edit this picture. It is a walk-cycle sprite sheet of eight frames of the same hare. Keep everything exactly the "
    "same in all eight frames: the poses, legs, arms, suit, spacing, size and style. Only add dark sunglasses to him in "
    "every frame, the same sunglasses each time, with his eyes glowing soft aqua like LEDs behind them. Plain flat pure "
    "white background, no text."
)
SIT_POSES = {  # Round 16: he sits on the pool's rim now and then, awake, edited from his standing pose
    "sit": ("stand", "he now sits on a low white ledge, upright, awake and relaxed, his hands resting on the ledge beside "
            "him and his feet dangling down in front of it", "soft aqua"),
    "sun-sit": ("sit", SUNGLASSES, "soft aqua")
}
OUTFIT_PROMPT = (
    "Edit this picture. Keep exactly the same character and everything he wears and holds: the same hare, the same "
    "light grey suit, shirt and tie, any coat, scarf, umbrella or sunglasses he has, the same face, fur, ears, "
    "proportions and the same polished stylised 3D style. Only this changes: {change}. His eyes glow {eyes} like LEDs. "
    "Full body, alone, on a plain flat pure white background with no shadow and no ground. No text, no other characters."
)
POSE_PROMPT = (
    "Edit this picture. Keep exactly the same character: the same hare, the same light grey suit, white shirt and dark "
    "tie, the same face, fur, ears, proportions and the same polished stylised 3D style. Only change his pose: he is "
    "now {pose}. His eyes glow {eyes} like LEDs. Full body, alone, on a plain flat pure white background with no "
    "shadow and no ground. No text, no other characters."
)
WEATHER_LIGHTS = {  # every light's picture, which the weather versions are edited from (option C, Round 6)
    "midday": f"{MASTER}.png", "night": f"{MASTER}-night.png", "morning": f"{MASTER}-morning.png",
    "golden": f"{MASTER}-golden.png", "sunset": f"{MASTER}-sunset.png", "bluehour": f"{MASTER}-bluehour.png"
}

# Read what has been spent so far
def load_ledger():
    # No ledger yet means nothing spent
    if not LEDGER.exists():
        return {"spent": 0.0, "pictures": []}
    return json.loads(LEDGER.read_text(encoding="utf-8"))

# Save what has been spent
def save_ledger(ledger):
    LEDGER.write_text(json.dumps(ledger, indent=2), encoding="utf-8")

# Ask Google for one picture (from a prompt, or an edit of a source picture) and return its bytes
def make_picture(prompt, source=None, aspect=ASPECT):
    from google import genai
    from google.genai import types
    client = genai.Client()
    config = types.GenerateContentConfig(response_modalities=["IMAGE"],
                                         image_config=types.ImageConfig(aspect_ratio=aspect, image_size=SIZE))
    contents = [types.Part.from_bytes(data=source.read_bytes(), mime_type="image/png"), prompt] if source else prompt
    response = client.models.generate_content(model=MODEL, contents=contents, config=config)
    candidate = response.candidates[0] if response.candidates else None

    # An empty reply (refused or failed): say why, so the pose can be retried or reworded
    if not candidate or not candidate.content or not candidate.content.parts:
        reason = candidate.finish_reason if candidate else getattr(response, "prompt_feedback", None)
        raise RuntimeError(f"Google sent back no picture (reason: {reason})")

    # Find the picture among the parts of the reply
    for part in candidate.content.parts:
        # The picture is the part that carries data
        if part.inline_data and part.inline_data.data:
            data = part.inline_data.data
            return data if isinstance(data, bytes) else base64.b64decode(data)
    raise RuntimeError("Google replied without a picture: " + (response.text or "no text"))

# Make one picture unless it exists already or would pass the cap
def make_one(ledger, name, prompt, source=None, aspect=ASPECT):
    path = OUT_FOLDER / f"{name}.png"

    # Never pay twice for the same picture
    if path.exists():
        print(f"  {path.name} is already there")
        return

    # Stop before going over the cap
    if ledger["spent"] + GUESS_PER_PICTURE > SPENDING_CAP:
        print(f"  Skipped {name}: it would pass the ${SPENDING_CAP:.2f} cap.")
        return

    # Try twice, since an empty reply often works the second time; then move on to the next picture
    for attempt in (1, 2):
        # A failed try is reported, not fatal
        try:
            picture = make_picture(prompt, source, aspect)
            break
        except RuntimeError as problem:
            print(f"  {name}, try {attempt}: {problem}")
    else:
        print(f"  Skipped {name}: no picture after 2 tries (an empty reply has no picture to pay for).")
        return
    path.write_bytes(picture)
    ledger["spent"] += GUESS_PER_PICTURE
    ledger["pictures"].append(name)
    save_ledger(ledger)
    print(f"  Saved {path.name}: about ${GUESS_PER_PICTURE:.2f} (total ${ledger['spent']:.2f} of ${SPENDING_CAP:.2f})")

# The same rooftop in each style, TRIES times
def run_styles(ledger):
    # Every style
    for style, wording in STYLES.items():
        # Every try of that style
        for version in range(1, TRIES + 1):
            make_one(ledger, f"rooftop-{style}-{version}", f"{SCENE} {wording}")

# The picked master edited to have an open spot of lawn for the character, TRIES times
def run_spot(ledger):
    # Every try of the edit
    for version in range(1, TRIES + 1):
        make_one(ledger, f"{MASTER}-spot-{version}", SPOT_EDIT, OUT_FOLDER / f"{MASTER}.png")

# The picked master redrawn in each of the other five lights, once each
def run_relight(ledger):
    # Every light but midday
    for light, wording in RELIGHTS.items():
        make_one(ledger, f"{MASTER}-{light}", RELIGHT_PROMPT.format(light=wording), OUT_FOLDER / f"{MASTER}.png")

# Each weather at the preview's lights, edited from that light's picture, once each
def run_weather(ledger):
    # Every preview light
    for light, source in WEATHER_LIGHTS.items():
        # Every kind of weather at that light
        for weather, wording in WEATHERS.items():
            prompt = WEATHER_PROMPT.format(weather=wording, keep_light=KEEP_LIGHT[light])
            make_one(ledger, f"{MASTER}-{light}-{weather}", prompt, OUT_FOLDER / source)

# The candidate characters, eight to a picture
def run_characters(ledger):
    # Every sheet
    for sheet, characters in CHARACTER_SHEETS.items():
        prompt = CHARACTER_PROMPT.format(top="; ".join(characters[:4]), bottom="; ".join(characters[4:]))
        make_one(ledger, f"characters-{sheet}", prompt)

# The hare in each of his poses, edited from the picked hare, once each (portrait, cut out later)
def run_poses(ledger):
    # Every pose
    for pose, (wording, eyes) in POSES.items():
        prompt = POSE_PROMPT.format(pose=wording, eyes=eyes)
        make_one(ledger, f"hare-{pose}", prompt, OUT_FOLDER / HARE, "2:3")

# The hare's outfit versions of his actions, each edited from the pose that already has that outfit (in order, so
# the in-between strides exist before their sunglasses versions)
def run_outfits(ledger):
    # Every outfit pose
    for pose, (source, change, eyes) in OUTFIT_POSES.items():
        source_path = OUT_FOLDER / f"hare-{source}.png"

        # The source pose has to exist (an earlier one may have failed)
        if not source_path.exists():
            print(f"  Skipped hare-{pose}: hare-{source}.png isn't there yet")
            continue
        make_one(ledger, f"hare-{pose}", OUTFIT_PROMPT.format(change=change, eyes=eyes), source_path, "2:3")

# Fog's trench coat outfit, each edited from the one before it so the coat stays the same
def run_trench(ledger):
    # Every trench coat pose, in order
    for pose, (source, change, eyes) in TRENCH_POSES.items():
        source_path = OUT_FOLDER / (HARE if source == "stand" else f"hare-{source}.png")

        # The source pose has to exist (an earlier one may have failed)
        if not source_path.exists():
            print(f"  Skipped hare-{pose}: hare-{source}.png isn't there yet")
            continue
        make_one(ledger, f"hare-{pose}", OUTFIT_PROMPT.format(change=change, eyes=eyes), source_path, "2:3")

# His sitting poses, in order, so the sunglasses one is edited from the plain one
def run_sit(ledger):
    # Every sitting pose
    for pose, (source, change, eyes) in SIT_POSES.items():
        source_path = OUT_FOLDER / (HARE if source == "stand" else f"hare-{source}.png")

        # The source pose has to exist (the one before may have failed)
        if not source_path.exists():
            print(f"  Skipped hare-{pose}: {source_path.name} isn't there yet")
            continue
        make_one(ledger, f"hare-{pose}", OUTFIT_PROMPT.format(change=change, eyes=eyes), source_path, "2:3")

# A whole walk cycle in one wide picture, so the strides belong together, TRIES times
def run_walk_cycle(ledger):
    # Every try
    for version in range(1, TRIES + 1):
        make_one(ledger, f"hare-walkcycle-{version}", WALK_CYCLE_PROMPT, OUT_FOLDER / "hare-walk-1.png", "21:9")

# The watch pose in each weather outfit, edited from that outfit's standing pose
def run_watch(ledger):
    # Every outfit's watch pose
    for pose, (source, change, eyes) in WATCH_POSES.items():
        make_one(ledger, f"hare-{pose}", OUTFIT_PROMPT.format(change=change, eyes=eyes), OUT_FOLDER / f"hare-{source}.png",
                 "2:3")

# The picked walk cycle with sunglasses, for sunny days, as one edit of the whole sheet so the strides stay matched
def run_sun_cycle(ledger):
    make_one(ledger, "hare-walkcycle-sun", SUN_CYCLE_PROMPT, OUT_FOLDER / PICKED_WALK, "21:9")

# Check the key, then run what was asked for
def main():
    # The key has to be in the environment
    if not os.environ.get("GEMINI_API_KEY"):
        print("Set GEMINI_API_KEY first (see the command Claude gave you).")
        sys.exit(1)
    OUT_FOLDER.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger()
    mode = sys.argv[1] if len(sys.argv) > 1 else "styles"

    # Each mode makes one set of pictures
    if mode == "styles":
        run_styles(ledger)
    elif mode == "spot":
        run_spot(ledger)
    elif mode == "relight":
        run_relight(ledger)
    elif mode == "weather":
        run_weather(ledger)
    elif mode == "characters":
        run_characters(ledger)
    elif mode == "poses":
        run_poses(ledger)
    elif mode == "outfits":
        run_outfits(ledger)
    elif mode == "trench":
        run_trench(ledger)
    elif mode == "walkcycle":
        run_walk_cycle(ledger)
    elif mode == "round10":
        run_trench(ledger)
        run_walk_cycle(ledger)
    elif mode == "round11":
        run_trench(ledger)
        run_sun_cycle(ledger)
    elif mode == "watch":
        run_watch(ledger)
    elif mode == "sit":
        run_sit(ledger)
    else:
        print("Modes: styles, spot, relight, weather, characters, poses, outfits, trench, walkcycle, round10, round11, "
              "watch, sit")
        sys.exit(1)
    print(f"Done. Spent about ${ledger['spent']:.2f} of ${SPENDING_CAP:.2f}. Pictures are in {OUT_FOLDER}")
main()

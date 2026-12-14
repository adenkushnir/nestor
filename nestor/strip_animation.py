# Segment animations for light strips: checks an animation written as data (building-block pieces, your own frames,
# or layers of them) and works out every segment's colour at a moment. The format is written up in docs/animations.md.
import json
import math
from nestor.govee import NAMED_COLORS
from nestor.govee import SPEEDS
from nestor.govee import mix
from nestor.govee import parse_color
PIECES = ("band", "gradient", "blocks", "fill", "sparkle", "comet", "ripple", "wave", "frames")
CYCLE_SECONDS = {"band": 4.0, "gradient": 10.0, "blocks": 0.6, "fill": 6.0, "sparkle": 0.25, "comet": 3.0,
                 "ripple": 2.5, "wave": 4.0}  # One loop at medium speed (blocks: one step; sparkle: one twinkle)
MOTIONS = {"band": ("forward", "back", "bounce"), "gradient": ("forward", "back", "none"),
           "blocks": ("forward", "back", "swap", "none"), "fill": ("fill", "empty", "fill-empty"),
           "comet": ("forward", "back"), "wave": ("forward", "back")}
SETTINGS = {"band": ("width", "softness", "motion"), "gradient": ("motion", "repeat"), "blocks": ("size", "motion"),
            "fill": ("motion", "from", "spread"), "sparkle": ("density",), "comet": ("tail", "motion"),
            "ripple": ("from",), "wave": ("waves", "motion"), "frames": ("frames", "fade", "loop")}
SHARED_SETTINGS = ("pattern", "colors", "background", "cycle")
SHARES = ("width", "softness", "density", "tail")  # Settings from 0 to 1
COUNTS = {"repeat": 8, "waves": 8, "size": 15}  # Whole-number settings and their largest value
SPREADS = ("forward", "back", "both")
BACKED_PIECES = ("band", "fill", "wave")  # Pieces whose second colour is their background
DEFAULT_PLACES = {"bottom left": 1, "left side": 3, "top left": 5, "top": 7, "top right": 9, "right side": 11,
                  "bottom right": 13, "bottom": 14}  # Segment numbers of places on the wall (strip_places in config)
MAX_LAYERS = 4
MAX_FRAMES = 200
MAX_SEGMENTS = 60
DARK = (0, 0, 0)

# A colour written in an animation: a name or #rrggbb (as in moods), "dark" for off, or c1 to c4 for the mood's own
# colours (counting round when the mood has fewer). Raises ValueError for anything else.
def resolve_color(text, mood_colors):
    word = str(text).strip().lower()

    # The mood's own colour, off, or a colour of its own
    if len(word) == 2 and word[0] == "c" and word[1] in "1234":
        own = mood_colors[(int(word[1]) - 1) % len(mood_colors)] if mood_colors else "white"
        return parse_color(own) or NAMED_COLORS["white"]
    elif word in ("dark", "off", "black"):
        return DARK
    color = parse_color(word)

    # Only colours Nestor knows
    if color is None:
        raise ValueError(f"unknown colour {text!r} in the animation; use a name, #rrggbb, dark, or c1 to c4")
    return color

# The segment (0-based) a "from" setting means: a segment number, start, end, or a place on the wall
def place_index(value, count, places):
    # A number, the strip's ends, or a named place
    if isinstance(value, bool):
        raise ValueError("from is a segment number or a place on the wall")
    elif isinstance(value, (int, float)):
        return max(1, min(count, int(value))) - 1
    word = str(value).strip().lower()
    named = {name.lower(): number for name, number in places.items()}

    # The ends, or a place
    if word == "start":
        return 0
    elif word == "end":
        return count - 1
    elif word in named:
        return max(1, min(count, int(named[word]))) - 1
    raise ValueError(f"unknown place {value!r}; use a segment number, start, end, or one of: "
                     f"{', '.join(sorted(named))}")

# The segments a frame's range key covers ("4-9" or "12"), as 0-based numbers
def range_segments(key):
    parts = str(key).replace(" ", "").split("-")

    # One number or two, from 1 up
    if len(parts) not in (1, 2) or not all(part.isdigit() for part in parts):
        raise ValueError(f"segment range {key!r} should look like \"4-9\" or \"12\"")
    first, last = int(parts[0]), int(parts[-1])

    # A range that runs forwards within the strip
    if not 1 <= first <= last <= MAX_SEGMENTS:
        raise ValueError(f"segment range {key!r} should run from 1 upwards, low to high")
    return range(first - 1, last)

# Check one number setting; raises ValueError if it's out of range
def check_number(name, value, lowest, highest, whole=False):
    # Numbers only (true and false don't count), whole ones where needed, within range
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} should be a number")
    elif whole and value != int(value):
        raise ValueError(f"{name} should be a whole number")
    elif not lowest <= value <= highest:
        raise ValueError(f"{name} should be from {lowest} to {highest}")

# Check one frame of a frames piece
def check_frame(frame, number):
    # A frame has colours and seconds
    if not isinstance(frame, dict) or set(frame) - {"colors", "seconds"} or "colors" not in frame:
        raise ValueError(f"frame {number} should be {{\"colors\": [...], \"seconds\": 0.5}}")
    check_number(f"frame {number}'s seconds", frame.get("seconds", 0.5), 0.02, 60)
    colors = frame["colors"]

    # A list stretched over the strip, or segment ranges
    if isinstance(colors, list):
        # 1 or more colours, each one Nestor knows
        if not 1 <= len(colors) <= MAX_SEGMENTS:
            raise ValueError(f"frame {number} should list 1 to {MAX_SEGMENTS} colours")

        # Each colour
        for color in colors:
            resolve_color(color, ["white"])
    elif isinstance(colors, dict) and colors:
        # Each range and its colour
        for key, color in colors.items():
            range_segments(key)
            resolve_color(color, ["white"])
    else:
        raise ValueError(f"frame {number}'s colors should be a list, or ranges like {{\"1-5\": \"red\"}}")

# Check one piece; raises ValueError saying what's wrong
def check_piece(piece, places):
    # A piece is an object naming a known pattern
    if not isinstance(piece, dict) or piece.get("pattern") not in PIECES:
        raise ValueError(f"each piece needs a pattern: one of {', '.join(PIECES)}")
    pattern = piece["pattern"]
    allowed = SHARED_SETTINGS + SETTINGS[pattern]
    unknown = sorted(set(piece) - set(allowed))

    # Only settings this piece has
    if unknown:
        raise ValueError(f"{pattern} doesn't have {', '.join(unknown)}; it takes {', '.join(allowed[1:])}")

    # Its own 1 to 4 colours, if it has them
    if "colors" in piece:
        # A short list
        if not isinstance(piece["colors"], list) or not 1 <= len(piece["colors"]) <= 4:
            raise ValueError("a piece's colors should be a list of 1 to 4 colours")

        # Each colour
        for color in piece["colors"]:
            resolve_color(color, ["white"])

    # A background colour, or none to let the layers below show
    if "background" in piece and str(piece["background"]).strip().lower() != "none":
        resolve_color(piece["background"], ["white"])

    # Each setting the piece was given
    for name, value in piece.items():
        # Shares, whole numbers, seconds, directions, places, and the frames
        if name in SHARES:
            check_number(name, value, 0, 1)
        elif name in COUNTS:
            check_number(name, value, 1, COUNTS[name], whole=True)
        elif name == "cycle":
            check_number(name, value, 0.05, 600)
        elif name == "motion" and value not in MOTIONS[pattern]:
            raise ValueError(f"{pattern}'s motion should be one of {', '.join(MOTIONS[pattern])}")
        elif name == "spread" and value not in SPREADS:
            raise ValueError(f"spread should be one of {', '.join(SPREADS)}")
        elif name == "from":
            place_index(value, MAX_SEGMENTS, places)
        elif name in ("fade", "loop") and not isinstance(value, bool):
            raise ValueError(f"{name} should be true or false")

    # Frames need at least one frame
    if pattern == "frames":
        frames = piece.get("frames")

        # A list of frames, not too long
        if not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
            raise ValueError(f"frames needs a list of 1 to {MAX_FRAMES} frames")

        # Each frame
        for number, frame in enumerate(frames, start=1):
            check_frame(frame, number)

# Read and check an animation (JSON text or already read): one piece, or {"layers": [up to 4 pieces]}. Returns it as
# read; raises ValueError saying what's wrong.
def check_animation(value, places=None):
    animation = value

    # JSON text is read first
    if isinstance(value, str):
        # Text that isn't JSON says where
        try:
            animation = json.loads(value)
        except ValueError as error:
            raise ValueError(f"the animation isn't valid JSON: {error}")

    # One piece, or layers of them
    if not isinstance(animation, dict):
        raise ValueError("an animation is one piece ({\"pattern\": ...}) or {\"layers\": [pieces]}")
    elif "layers" in animation:
        # Layers alone, 1 to 4 of them
        if set(animation) != {"layers"} or not isinstance(animation["layers"], list) or not \
                1 <= len(animation["layers"]) <= MAX_LAYERS:
            raise ValueError(f"layers should be the only key, with a list of 1 to {MAX_LAYERS} pieces")
        pieces = animation["layers"]
    else:
        pieces = [animation]

    # Each piece
    for piece in pieces:
        check_piece(piece, places or DEFAULT_PLACES)
    return animation

# A repeatable random number from 0 to 1 for two numbers (the Mood studio page uses the same sum)
def noise(first, second):
    value = math.sin(first * 127.1 + second * 311.7) * 43758.5453
    return value - math.floor(value)

# Smoothed share from 0 to 1, easing in and out
def smooth(share):
    return share * share * (3 - 2 * share)

# How far apart two places on a looped strip are, the short way round
def loop_distance(first, second, count):
    apart = abs(first - second) % count
    return min(apart, count - apart)

# One frames piece's colour for each segment at a moment
def frames_colors(piece, mood_colors, speed, t, count):
    frames = piece["frames"]
    lengths = [frame.get("seconds", 0.5) * speed for frame in frames]
    total = sum(lengths)
    at = min(t, total - 1e-6) if piece.get("loop", True) is False else t % total
    index = 0

    # Find the frame playing now
    while index < len(frames) - 1 and at >= lengths[index]:
        at -= lengths[index]
        index += 1
    following = (index + 1) % len(frames) if piece.get("loop", True) is not False else min(index + 1, len(frames) - 1)
    now = frame_colors(frames[index], mood_colors, count)

    # Fading frames blend into the next one
    if piece.get("fade"):
        upcoming = frame_colors(frames[following], mood_colors, count)
        return [mix(this, that, min(1.0, at / lengths[index])) for this, that in zip(now, upcoming)]
    return now

# One frame's colour for each segment: a list stretched over the strip, or ranges (segments not named are dark)
def frame_colors(frame, mood_colors, count):
    colors = frame["colors"]

    # Stretched, or by range
    if isinstance(colors, list):
        resolved = [resolve_color(color, mood_colors) for color in colors]
        return [resolved[index * len(resolved) // count] for index in range(count)]
    shown = [DARK] * count

    # Each range, in the order written
    for key, color in colors.items():
        resolved = resolve_color(color, mood_colors)

        # Each segment in the range that the strip has
        for index in range_segments(key):
            # Segments past the end of a shorter strip are skipped
            if index < count:
                shown[index] = resolved
    return shown

# One piece's (colour, cover) for each segment at t seconds; cover 1 hides the layers below, 0 lets them show
def piece_frame(piece, mood_colors, speed, t, count, places):
    pattern = piece["pattern"]

    # Frames make their own colours
    if pattern == "frames":
        return [(color, 1.0) for color in frames_colors(piece, mood_colors, speed, t, count)]
    colors = [resolve_color(color, mood_colors) for color in piece.get("colors") or mood_colors or ["white"]]
    background = str(piece.get("background", "")).strip().lower()
    cycle = piece.get("cycle", CYCLE_SECONDS[pattern]) * speed
    phase = (t / cycle) % 1
    lap = int(t // cycle)
    motion = piece.get("motion", MOTIONS.get(pattern, ("forward",))[0])

    # The background: none, one given, the second colour for band, fill and wave, or dark
    if background == "none":
        behind = None
    elif background:
        behind = resolve_color(background, mood_colors)
    elif pattern in BACKED_PIECES and len(colors) > 1:
        behind = colors[1]
    else:
        behind = DARK
    shown = []

    # Each segment
    for index in range(count):
        lit = colors[0]
        share = 1.0

        # How much of the piece's colour this segment shows now
        if pattern == "band":
            half = max(0.6, piece.get("width", 0.2) * count / 2)
            soft = piece.get("softness", 0.5)

            # Bounce runs end to end and back; forward and back wrap round the strip
            if motion == "bounce":
                distance = abs(index - (1 - abs(1 - 2 * phase)) * (count - 1))
            else:
                distance = loop_distance(index, (phase if motion == "forward" else 1 - phase) * count, count)
            share = 1.0 if distance <= half * (1 - soft) else max(0.0, 1 - (distance - half * (1 - soft)) /
                                                                   (half * soft + 0.5))
        elif pattern == "gradient":
            offset = {"forward": -phase, "back": phase}.get(motion, 0)
            position = ((index / count) * piece.get("repeat", 1) + offset) % 1 * len(colors)
            step = int(position)
            lit = mix(colors[step % len(colors)], colors[(step + 1) % len(colors)], smooth(position - step))
        elif pattern == "blocks":
            size = int(piece.get("size", 2))
            moved = {"forward": index - lap, "back": index + lap}.get(motion, index)
            lit = colors[(moved // size + (lap if motion == "swap" else 0)) % len(colors)]
        elif pattern == "fill":
            level = {"fill": phase, "empty": 1 - phase}.get(motion, 1 - abs(1 - 2 * phase))
            start = place_index(piece.get("from", 1), count, places)
            spread = piece.get("spread", "forward")

            # How far this segment is from the start, the way the fill spreads
            if spread == "both":
                distance = loop_distance(index, start, count) * 2
            else:
                distance = (index - start) % count if spread == "forward" else (start - index) % count
            share = max(0.0, min(1.0, level * count - distance))
        elif pattern == "sparkle":
            share = 0.0

            # The last four twinkles, newest first, each fading as it ages
            for age in range(4):
                # A segment twinkles now and then
                if noise(index, lap - age) < piece.get("density", 0.15) and 1 - age / 4 > share:
                    share = 1 - age / 4
                    lit = colors[int(noise(index + 9, lap - age) * len(colors)) % len(colors)]
        elif pattern == "comet":
            tail = max(1.0, piece.get("tail", 0.4) * count)
            place = index if motion == "forward" else count - 1 - index
            behind_head = (phase * count - place) % count
            share = 1 - behind_head / tail if behind_head < tail else 0.0
            lit = colors[lap % len(colors)]
        elif pattern == "ripple":
            start = place_index(piece.get("from", "top"), count, places)
            reach = count / 2 + 2
            share = max(0.0, 1 - abs(loop_distance(index, start, count) - phase * reach) / 1.3)
            lit = colors[lap % len(colors)]
        elif pattern == "wave":
            direction = -1 if motion == "forward" else 1
            share = 0.5 + 0.5 * math.sin(2 * math.pi * ((index / count) * piece.get("waves", 1) + direction * phase))
        shown.append((mix(behind, lit, share), 1.0) if behind is not None else (lit, share))
    return shown

# Every segment's colour, as count (r, g, b), for an animated mood t seconds after it started. The mood's speed
# stretches every piece's timing, and its brightness is left to the light's own brightness setting.
def frame(animation, mood, t, count, places=None):
    mood_colors = list(mood.get("colors") or ["white"])
    speed = SPEEDS.get(mood.get("speed"), 1.0)
    pieces = animation["layers"] if "layers" in animation else [animation]
    shown = [DARK] * count

    # Each layer over the ones below it
    for piece in pieces:
        layer = piece_frame(piece, mood_colors, speed, t, count, places or DEFAULT_PLACES)
        shown = [mix(below, color, cover) for below, (color, cover) in zip(shown, layer)]
    return [tuple(int(part) for part in color) for color in shown]

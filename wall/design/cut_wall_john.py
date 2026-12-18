# Cuts John (the hare) out of each of his video clips for the wall's home screen: keys out the white in every frame,
# scales him to match his still poses, finds his glowing eyes in each frame, and saves a sheet of frames with numbers
import json
import sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[2]
VIDEOS = ROOT / "data" / "wall-scenes" / "video"
SCENE_JS = ROOT / "nestor" / "pages" / "wall" / "scene.js"  # its POSES table is the live one
OUT = ROOT / "data" / "wall-scenes" / "cut"
ACROSS = 12  # frames in a row of a sheet
SHEET_SCALE = 0.5  # sheet pixels for one pixel of the still cut-outs (they stand 230 tall, he's at most 72 on the wall)
CROP = (280, 1000)  # the part of a clip's width he can be in, so frames stay small in memory
WALK_TALL = 227  # the strides' height in the still cut-outs' units (as the drawn strides)
WALK_FRAMES = 12  # frames in one stride cycle
EYE_PIXELS = 20  # fewer eye-coloured pixels than this in a frame means his eyes aren't seen
HEAD_BOX = (70, 45)  # half the width and height of the patch around his eyes that's followed, in a clip's pixels
HEAD_REACH = 30  # how far his head is looked for each way from where it was in the frame before
# Each clip: the still pose it belongs to (whose size it takes), whether it's a walk, and the move's own name when it
# isn't the pose's (an idle move that starts and ends on his resting pose)
CLIPS = {
    "hare-idle-1": ("stand", False), "hare-sunglasses-1": ("sunglasses", False), "hare-umbrella-1": ("umbrella", False),
    "hare-watch-1": ("watch", False), "hare-look-1": ("look", False), "hare-sun-watch-1": ("sun-watch", False),
    "hare-sun-tie-1": ("sun-tie", False), "hare-sun-look-1": ("sun-look", False),
    "hare-umbrella-watch-1": ("umbrella-watch", False), "hare-sun-listening-1": ("sun-listening", False),
    "hare-sun-thinking-1": ("sun-thinking", False), "hare-umbrella-listening-1": ("umbrella-listening", False),
    "hare-snow-thinking-1": ("snow-thinking", False), "hare-dozing-1": ("dozing", False),
    "hare-dozing-umbrella-1": ("dozing-umbrella", False), "hare-walk-1": ("cycle", True),
    "hare-sun-walk-1": ("sun-cycle", True), "hare-snow-shiver-1": ("snow", False, "snow-shiver"),
    "hare-sit-1": ("sit", False), "hare-sun-sit-1": ("sun-sit", False)
}
IDLE_MOVES = ["ears", "stretch", "bounce", "around", "sky"]  # his idle moves, each in his suit and his sunglasses

# Add the idle moves, each sized by the resting pose it starts and ends on
for idle_move in IDLE_MOVES:
    CLIPS[f"hare-{idle_move}-1"] = ("stand", False, idle_move)
    CLIPS[f"hare-sun-{idle_move}-1"] = ("sunglasses", False, f"sun-{idle_move}")
SITTING = ("dozing", "sit", "sun-sit")  # poses where he sits on a pale ledge, which is cut away with the white
# The sitting-up poses have no still on the wall (only their video), so their size and eyes are here, measured from
# their pictures; he's placed by his seat (where his hands rest on the ledge), so his legs hang over the pool's edge
SEATED = {"sit": {"w": 97, "h": 235, "eyes": [[0.412, 0.241], [0.594, 0.243]]},
          "sun-sit": {"w": 97, "h": 235, "eyes": [[0.416, 0.251], [0.581, 0.251]]}}

# Every frame of a clip, cropped to where he can be
def read_frames(clip):
    video = cv2.VideoCapture(str(VIDEOS / f"wall-{clip}.mp4"))
    frames = []

    # Read until the clip runs out
    while True:
        ok, frame = video.read()

        # The end of the clip
        if not ok:
            break
        frames.append(frame[:, CROP[0]:CROP[1]])
    return frames

# How see-through each pixel is (0 background, 255 him): white reached from the edges is background, then only his
# own shape is kept; white gaps inside him go too, and when sitting the pale ledge he sits on (upright: sitting up)
def cut_mask(frame, dozing, upright=False):
    lowest = frame.min(axis=2).astype(int)
    spread = frame.max(axis=2).astype(int) - lowest
    whiteish = ((lowest > 228) & (spread < 18)).astype(np.uint8)
    count, white_labels, white_stats, white_middles = cv2.connectedComponentsWithStats(whiteish)
    edges = np.unique(np.concatenate([white_labels[0], white_labels[-1], white_labels[:, 0], white_labels[:, -1]]))
    background = np.isin(white_labels, edges[edges > 0])
    solid = (~background).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid)
    biggest = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    mask = labels == biggest
    mask &= ~((lowest > 247) & (spread < 14))
    ys = np.nonzero(mask)[0]
    gaps_below = ys.min() + (ys.max() - ys.min()) * 0.42  # his white shirt is above this
    gaps = [label for label in range(1, len(white_stats)) if label not in edges
            and white_stats[label, cv2.CC_STAT_AREA] >= 60 and white_middles[label][1] > gaps_below]

    # White gaps closed in by him (between an arm and his side, between his legs) lower than his shirt go too
    if gaps:
        mask &= ~np.isin(white_labels, gaps)

    # Sitting on a ledge: its pale grey block in his lower part goes
    if dozing and len(ys):
        top, bottom = ys.min(), ys.max()
        lower = np.zeros_like(mask)
        lower[int(top + (bottom - top) * 0.55):] = True
        brightest = 182 if upright else 200  # sitting up, its shaded front reaches darker greys
        mask &= ~(lower & (spread < 14) & (frame.max(axis=2) > brightest))

    # Sitting up: the holes that left in his trousers' highlights close again, and only his own shape is kept
    if upright and len(ys):
        mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)) > 0
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
        mask = labels == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()

    # Standing: a pale grey smear of floor or snow by his feet goes (his feet are brown fur, his coat is dark)
    if not dozing and len(ys):
        top, bottom = ys.min(), ys.max()
        feet = np.zeros_like(mask)
        feet[int(bottom - (bottom - top) * 0.1):] = True
        mask &= ~(feet & (spread < 22) & (frame.max(axis=2) > 200))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))

        # Only his own shape is kept: bits of the smear cut off from him go too
        if count > 2:
            mask = labels == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    mask = cv2.erode(mask.astype(np.uint8) * 255, np.ones((3, 3), np.uint8))
    return cv2.GaussianBlur(mask, (0, 0), 1.2)

# The box around everything solid in a mask: left, top, right, bottom (one past)
def box_of(mask):
    ys, xs = np.nonzero(mask > 128)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1

# The centres of his glowing teal eyes in a walking frame, in the frame's pixels, or None when they aren't seen
def find_eyes(frame, mask):
    left, top, right, bottom = box_of(mask)
    head = frame[top:top + int((bottom - top) * 0.4)]
    solid = mask[top:top + int((bottom - top) * 0.4)] > 200
    blue, green, red = [head[:, :, channel].astype(int) for channel in range(3)]
    teal = (green - red > 45) & (blue - red > 35)
    ys, xs = np.nonzero(solid & teal)

    # Too few means shut, hidden or behind dark glasses
    if len(xs) < EYE_PIXELS:
        return None
    middle = np.median(xs)
    eyes = []

    # The left and right eye, split at the middle
    for side in (xs <= middle, xs > middle):
        # A side with nothing is an eye hidden by the head's turn
        if side.any():
            eyes.append([float(xs[side].mean()), float(ys[side].mean() + top)])
    return eyes

# His eyes in every frame of a standing or sitting clip, in the frames' pixels: they start where the still pose has
# them (the first frame is the still's own picture) and move with his head, followed by matching the first frame's
# head in each frame; None for poses with no eyes to glow
def follow_eyes(frames, first_box, still_eyes):
    # Dozing and other poses without eyes
    if not still_eyes:
        return [None] * len(frames)
    left, top, right, bottom = first_box
    eyes = [[left + x * (right - left), top + y * (bottom - top)] for x, y in still_eyes]
    middle_x = round(sum(x for x, _ in eyes) / len(eyes))
    middle_y = round(sum(y for _, y in eyes) / len(eyes))
    half_width, half_height = HEAD_BOX
    first = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)
    head = first[middle_y - half_height:middle_y + half_height, middle_x - half_width:middle_x + half_width]
    shift = (0, 0)
    found = []

    # Each frame: find the head near where it was last, keep the old place when the match is weak (a turn, a blink)
    for frame in frames:
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        from_x = max(0, middle_x + shift[0] - half_width - HEAD_REACH)
        from_y = max(0, middle_y + shift[1] - half_height - HEAD_REACH)
        window = grey[from_y:middle_y + shift[1] + half_height + HEAD_REACH,
                      from_x:middle_x + shift[0] + half_width + HEAD_REACH]
        scores = cv2.matchTemplate(window, head, cv2.TM_CCOEFF_NORMED)
        _, best, _, (at_x, at_y) = cv2.minMaxLoc(scores)

        # A good match moves the eyes along with the head
        if best > 0.5:
            shift = (from_x + at_x - (middle_x - half_width), from_y + at_y - (middle_y - half_height))
        found.append([[x + shift[0], y + shift[1]] for x, y in eyes])
    return found

# For a walk: the stretch of frames that makes one clean stride cycle (first, one past last), found where a frame
# looks most like one a cycle later
def stride_cycle(masks):
    small = [cv2.resize(mask, (48, 96), interpolation=cv2.INTER_AREA).astype(float) for mask in masks]
    best = None

    # Each length a cycle could be (half a second to two seconds at 24 a second)
    for length in range(12, 49):
        # Each start in the clip's middle, away from how it begins and ends
        for start in range(24, len(masks) - length - 12):
            score = np.abs(small[start] - small[start + length]).mean() + length * 0.02

            # Keep the closest match
            if best is None or score < best[0]:
                best = (score, start, length)
    return best[1], best[1] + best[2]

# Make a frame's picture see-through outside him and shrink it to the sheet's size without pale fringes
def shrink(frame, mask, size):
    alpha = mask.astype(np.float32) / 255
    colour = frame[:, :, ::-1].astype(np.float32) * alpha[:, :, None]
    colour = cv2.resize(colour, size, interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)
    colour = np.where(alpha[:, :, None] > 0.004, colour / np.maximum(alpha[:, :, None], 0.004), 0)
    rgba = np.dstack([np.clip(colour, 0, 255), alpha * 255]).round().astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")

# Cut one clip at a frame rate: save its sheet and return its numbers for the wall
def cut_clip(clip, rate, poses):
    take = clip if clip in CLIPS else clip.rsplit("-", 1)[0] + "-1"  # a later take is cut like the first
    pose, walking, *own_name = CLIPS[take]
    name = own_name[0] if own_name else pose
    frames = read_frames(clip)
    dozing = pose.startswith(SITTING)
    every = range(len(frames)) if walking else range(0, len(frames), {12: 2, 24: 1}.get(rate, 3))
    masks = {number: cut_mask(frames[number], dozing, pose in SEATED) for number in every}  # only the frames that can be picked

    # A walk plays one stride cycle; anything else the whole clip at the rate
    if walking:
        first, last = stride_cycle([masks[number] for number in every])
        picks = [round(first + (last - first) * number / WALK_FRAMES) for number in range(WALK_FRAMES)]
        units_tall = WALK_TALL
    else:
        first, last = 0, len(frames)
        picks = [round(number * 24 / rate) for number in range(len(frames) * rate // 24)]
        units_tall = poses[pose]["h"]
    boxes = np.array([box_of(masks[number]) for number in picks])
    left, top = boxes[:, 0].min() - 3, boxes[:, 1].min() - 3
    right, bottom = boxes[:, 2].max() + 3, boxes[:, 3].max() + 3
    start_box = box_of(masks[picks[0]])

    # His size and his feet: from the first frame (the still pose's own picture), or for a walk the cycle's tallest
    if walking:
        scale = units_tall / (boxes[:, 3] - boxes[:, 1]).max()
        feet_x = np.median((boxes[:, 0] + boxes[:, 2]) / 2)
    else:
        scale = units_tall / (start_box[3] - start_box[1])
        feet_x = (start_box[0] + start_box[2]) / 2
    feet_y = np.median(boxes[:, 3]) if walking else start_box[3]

    # Sitting up: placed by his seat, the widest row of his middle (his hands out on the ledge)
    if pose in SEATED:
        widths = (masks[picks[0]] > 128).sum(axis=1)
        tall = start_box[3] - start_box[1]
        middle = slice(start_box[1] + tall * 2 // 5, start_box[1] + tall * 3 // 4)
        feet_y = middle.start + int(widths[middle].argmax())
    size = (max(1, round((right - left) * scale * SHEET_SCALE)), max(1, round((bottom - top) * scale * SHEET_SCALE)))
    rows = -(-len(picks) // ACROSS)
    sheet = Image.new("RGBA", (size[0] * ACROSS, size[1] * rows))
    eyes_by_frame = []
    last_eyes = None
    found = 0
    followed = None if walking else follow_eyes([frames[number] for number in picks], start_box, poses[pose]["eyes"])

    # Each frame: cut, shrink, place on the sheet, and note where his eyes are
    for place, number in enumerate(picks):
        frame = frames[number][top:bottom, left:right]
        mask = masks[number][top:bottom, left:right]
        sheet.paste(shrink(frame, mask, size), ((place % ACROSS) * size[0], (place // ACROSS) * size[1]))

        # Walking: found by their colour; otherwise followed with his head (in the cropped frame's pixels)
        if walking:
            eyes = find_eyes(frame, mask)
        else:
            eyes = [[x - left, y - top] for x, y in followed[place]] if followed[place] else None

        # Seen: keep them as shares of the frame; not seen: the last ones stay (a blink doesn't put the glow out)
        if eyes:
            found += 1
            last_eyes = [[round(x / (right - left), 3), round(y / (bottom - top), 3)] for x, y in eyes]
        eyes_by_frame.append(last_eyes)

    # Frames before the eyes were first seen take the first ones that were
    if found:
        first_seen = next(eyes for eyes in eyes_by_frame if eyes)
        eyes_by_frame = [eyes or first_seen for eyes in eyes_by_frame]
    else:
        eyes_by_frame = []
    folder = OUT / f"{rate}fps"
    folder.mkdir(parents=True, exist_ok=True)
    sheet.save(folder / f"john-{name}.webp", quality=88, method=6)
    print(f"  {clip} -> john-{name}: {len(picks)} frames of {size[0]}x{size[1]} (frames {first}-{last}), "
          f"eyes seen in {found}")
    info = {"frames": len(picks), "across": ACROSS, "cell": list(size),
            "units": [round((right - left) * scale, 1), round((bottom - top) * scale, 1)],
            "feet": [round((feet_x - left) / (right - left), 3), round((feet_y - top) / (bottom - top), 3)],
            "eyes": eyes_by_frame, "walk": walking, "rate": rate}

    # An idle move of its own shows its resting pose's still picture once it has played
    if name != pose:
        info["still"] = pose
    return name, info

# Cut every clip (or the ones named) at the frame rate asked for (12 by default) and save their numbers
def main():
    rate = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    wanted = sys.argv[2:] or list(CLIPS)
    table = SCENE_JS.read_text(encoding="utf-8").split("const POSES = {standing: 230, poses: ")[1]
    poses = {**json.loads(table.split("}};")[0] + "}"), **SEATED}
    numbers_file = OUT / f"{rate}fps" / "john-moves.json"
    numbers = json.loads(numbers_file.read_text()) if numbers_file.exists() else {}
    print(f"Cutting at {rate} frames a second:")

    # Each clip asked for
    for clip in wanted:
        pose, info = cut_clip(clip, rate, poses)
        numbers[pose] = info
        numbers_file.write_text(json.dumps({"rate": rate, **{key: value for key, value in numbers.items()
                                                               if key != "rate"}}, indent=1))

# Run only when started directly
if __name__ == "__main__":
    main()

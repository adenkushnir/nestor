# Strip animations

A mood can carry an **animation** that plays along a light strip's segments: a band sweeping round the wall, a
gradient sliding along it, your own frames. This page is the whole format, so a person or a Claude chat can write new
animations without changing Nestor's code.

## How it works

- **Which lights:** light strips Nestor knows the segments of (`SEGMENT_COUNTS` in `nestor/govee.py`; today the
  Govee H618C, which has 15). Every other light (like the H6006 bulbs) ignores the animation and plays the mood's
  `effect` as usual.
- **How:** over the home Wi-Fi, with Govee's fast "razer" stream (the one Govee's PC app uses for DreamView and Razer
  Chroma). Nestor sends the strip a frame **20 times a second**: one colour for each segment. No Govee account or
  cloud is involved. Govee doesn't document this stream, so a light update could change it.
- **The strip's brightness** is the mood's `brightness`; the animation sets the colours.
- **Signals win:** an alert flash or John's glow pauses the animation on that strip, and it carries on afterwards.
  Changing the strip in another app (Google Home, Govee) lets go of it, as with any mood.

## Where it goes

The animation is one more field of a mood, beside the usual ones:

```json
{
  "name": "Lighthouse",
  "colors": ["cool white", "indigo"],
  "effect": "breathe",
  "speed": "medium",
  "brightness": 85,
  "animation": {"pattern": "band", "width": 0.25, "softness": 0.6, "motion": "bounce"}
}
```

With the Nestor connector (Claude Code or Claude Desktop) or John: `preview_mood` takes it as JSON text in its
`animation` field; `adjust_mood` replaces it (or `"none"` takes it away); `save_mood` and `use_mood` keep it with the
mood; `list_moods` shows it.

## The animation

An animation is **one piece**:

```json
{"pattern": "gradient", "motion": "forward"}
```

or **layers** of 1 to 4 pieces, each drawn over the ones before it:

```json
{"layers": [{"pattern": "gradient", "motion": "back", "repeat": 2},
            {"pattern": "sparkle", "density": 0.06, "colors": ["white"], "background": "none"}]}
```

### Settings every piece can have

| Setting | What it does | Default |
| --- | --- | --- |
| `pattern` | Which piece (below). Required. | |
| `colors` | 1 to 4 colours for this piece. | the mood's colours |
| `background` | The colour where the piece isn't lit; `"none"` lets the layer below show through. | dark (band, fill and wave: their second colour) |
| `cycle` | Seconds for one loop at medium speed. | the piece's own (below) |

The mood's `speed` stretches every piece's timing: `slow` takes twice as long, `fast` half. So "slower" and "faster"
still work on an animated mood.

**Colours** are the names moods use (red, orange, amber, gold, yellow, lime, green, teal, aqua, cyan, blue, indigo,
purple, violet, pink, magenta, white, warm white, cool white), `#rrggbb`, `dark` (off), or **`c1` to `c4`** for the
mood's own colours. Using `c1`... keeps an animation working when the mood's colours change, as with a mood that asks
for colours each time.

**Directions:** `forward` runs from segment 1 to the last; `back` the other way. Moving pieces wrap round the strip
with no gap, so on a strip that goes all the way round a wall they circle it.

**Places** (for `from`): a segment number (1 is the strip's start), `start`, `end`, or a named place. The usual names
suit a strip that starts at the bottom left of a wall and runs clockwise: `bottom left` (1), `left side` (3),
`top left` (5), `top` (7), `top right` (9), `right side` (11), `bottom right` (13), `bottom` (14). Set your own in
`config.yaml` as `strip_places`, e.g. `{"door": 4, "top": 8}`.

### The pieces

| Piece | What you see | Its settings | One loop |
| --- | --- | --- | --- |
| `band` | A soft band of the first colour moves along. | `width` 0-1 (share of the strip, 0.2), `softness` 0-1 (0.5), `motion` forward / back / bounce | 4 s |
| `gradient` | The colours spread along the strip and slide. | `motion` forward / back / none, `repeat` 1-8 (times the colours repeat along it, 1) | 10 s |
| `blocks` | Alternating blocks of the colours. | `size` 1-15 segments (2), `motion` forward / back (march a step at a time) / swap (trade colours) / none | 0.6 s a step |
| `fill` | The first colour fills the strip, then empties. | `motion` fill / empty / fill-empty, `from` a place (1), `spread` forward / back / both | 6 s |
| `sparkle` | Random segments twinkle and fade. | `density` 0-1 (0.15) | 0.25 s a twinkle |
| `comet` | A bright head with a fading tail; a new colour each lap. | `tail` 0-1 (0.4), `motion` forward / back | 3 s |
| `ripple` | Rings spread out from a place; a new colour each ring. | `from` a place (top) | 2.5 s |
| `wave` | Brightness rolls along between the first colour and the background. | `waves` 1-8 (1), `motion` forward / back | 4 s |
| `frames` | Your own frames, played in order. | `frames` (below), `fade` true / false, `loop` true / false | the frames' seconds |

### Your own frames

```json
{"pattern": "frames", "fade": true, "loop": true, "frames": [
  {"colors": ["dark"], "seconds": 0.5},
  {"colors": ["dark", "c1", "dark"], "seconds": 0.12},
  {"colors": {"1-5": "red", "11-15": "c2"}, "seconds": 0.3}
]}
```

- Each frame has `colors` and `seconds` (0.02 to 60; 0.5 if left out).
- `colors` as a **list** is stretched over the strip: 1 colour fills it, 3 split it into thirds, 15 give one per
  segment.
- `colors` as **ranges** names segments: `{"1-5": "red", "12": "blue"}`. Segments not named are dark.
- `fade: true` blends each frame into the next; `loop: false` plays once and holds the last frame.
- Up to 200 frames.

## Examples

| Name | Mood colours, effect, speed | Animation |
| --- | --- | --- |
| Lighthouse | cool white, indigo; breathe; medium | `{"pattern": "band", "width": 0.25, "softness": 0.6, "motion": "bounce"}` |
| Lava Lamp | red, orange, magenta; drift; slow | `{"pattern": "gradient", "motion": "forward"}` |
| Candy Cane | red, white; party; medium | `{"pattern": "blocks", "size": 2, "motion": "forward"}` |
| Hourglass | amber; breathe; slow | `{"pattern": "fill", "motion": "fill-empty", "from": "top", "spread": "both"}` |
| Starfield | white, cyan; flicker; medium | `{"pattern": "sparkle", "density": 0.12, "background": "#0a0a40"}` |
| Shooting Star | cool white; breathe; medium | `{"pattern": "comet", "tail": 0.4}` |
| Raindrop | aqua, blue; drift; medium | `{"pattern": "ripple", "from": "top"}` |
| Ocean Swell | teal, blue; drift; slow | `{"pattern": "wave", "waves": 1}` |
| Heartbeat | red; breathe; medium | the frames example above, with `"dark"` and `"c1"` frames |
| Northern Lights | green, teal, purple; drift; slow | the layers example above |

## Mistakes

`preview_mood` checks an animation before anything changes and says what's wrong: an unknown piece or setting (and
which settings that piece takes), a number out of range, a colour or place Nestor doesn't know, a bad segment range.
Nothing on the lights changes until it's right.

## For developers

- `nestor/strip_animation.py`: `check_animation()` checks the format; `frame()` gives every segment's colour at a
  moment. Pure functions, no lights needed.
- `nestor/govee.py`: `stream_animations()` sends the frames; `razer_packet()` builds the stream's packets (`0xBB`,
  length, command, data, XOR). A new strip model needs its segment count in `SEGMENT_COUNTS`.
- Tests: `.venv/Scripts/python -m unittest discover tests`.

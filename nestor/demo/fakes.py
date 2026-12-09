# Stand-ins for what the laptop can't reach in the demo: the weather at home (whatever the demo page picked), an NJ
# Transit board between two made-up stations, and Spotify (a made-up song on the wall's Now playing card, with no sound)
import datetime
import math
import random
import time
from nestor import weather
from nestor.demo import state
from nestor.weather import WEATHER_WORDS
HOME = {"setting": "Elmwood", "name": "Elmwood", "latitude": 40.35, "longitude": -74.66}
SUNRISE = "06:58"
SUNSET = "16:32"
# Open-Meteo weather codes for each of the demo's weathers, and a temperature (°F) for the middle of the afternoon
CODES = {"clear": 0, "partly": 2, "overcast": 3, "wet": 63, "storm": 95, "snow": 73, "fog": 45}
WARMEST = {"clear": 54, "partly": 51, "overcast": 47, "wet": 48, "storm": 58, "snow": 31, "fog": 45}
WET = ("wet", "storm", "snow")
RAIN_LATER_HOURS = 3  # Overcast turns to rain this many hours from now, so the wall shows its rain heads-up
# The made-up line: stations with their two-letter codes and minutes from the first one
STOPS = [("EW", "Elmwood", 0), ("CP", "Cedar Park", 6), ("MJ", "Millbrook Junction", 14), ("RV", "Riverside", 21),
         ("HS", "Harbor Street", 38)]
TRAIN_EVERY_MINUTES = 26
FIRST_TRAIN = 5 * 60 + 12  # 5:12 AM
LAST_TRAIN = 23 * 60 + 40  # 11:40 PM
# Made-up songs: what's asked for picks a matching one (or any)
SONGS = [("Blue Hour Drive", "The Low Lanterns", "Night Signals", "jazz", 214000),
         ("Paper Planets", "Juniper Vale", "Soft Orbit", "pop", 198000),
         ("Copper Streetlights", "Ellis Monroe Trio", "After Ten", "jazz", 241000),
         ("Run the Long Way", "Northbound Static", "Mile Markers", "rock", 226000),
         ("Rain on Glass", "Mira Okafor", "Window Seat", "chill", 187000),
         ("Golden Hour Again", "The Fable Kids", "Sunset Club", "indie", 203000),
         ("Low Tide Waltz", "Harbor Strings", "Sea Room", "classical", 265000),
         ("Fast Feet", "DJ Parallel", "Lunge", "workout", 176000)]
home_setting = ""  # config.yaml's home_location, which gets the made-up weather (set when the demo starts)
real_find_location = weather.find_location  # The real look-ups, for places that aren't home
real_forecast = weather.forecast
real_hourly = weather.hourly

# True for the demo's home: no place at all, config.yaml's home_location, or the made-up town's name
def is_home(setting):
    return str(setting or "").strip().lower() in ("", home_setting.strip().lower(), HOME["setting"].lower())

# The home place for the weather and journeys (made up for the demo); any other place is looked up for real
def find_location(setting):
    # A card or journey somewhere else
    if not is_home(setting):
        return real_find_location(setting)
    return dict(HOME)

# The temperature at a time of day: warmest mid-afternoon, coldest before dawn
def temperature(moment):
    hours = moment.hour + moment.minute / 60
    return round(WARMEST[state.weather] - 6 + 6 * math.cos((hours - 15) / 24 * 2 * math.pi))

# The weather code at a moment: overcast skies turn to rain a few hours on
def code_at(moment, now):
    # Overcast turns wet later; everything else stays as picked
    if state.weather == "overcast" and moment >= now + datetime.timedelta(hours=RAIN_LATER_HOURS):
        return CODES["wet"]
    return CODES[state.weather]

# The demo's weather in the shape of nestor.weather.forecast; any other place gets its real weather
def forecast(setting, temperature_unit="fahrenheit", days_ahead=0, now=None):
    # A weather card for another city
    if not is_home(setting):
        return real_forecast(setting, temperature_unit, days_ahead, now)
    now = datetime.datetime.now()
    day = (now + datetime.timedelta(days=days_ahead)).date()
    wet = state.weather in WET
    rain_from = None

    # Overcast today brings rain later; a wet day is wet from now
    if state.weather == "overcast" and days_ahead == 0:
        rain_from = (now + datetime.timedelta(hours=RAIN_LATER_HOURS)).strftime("%H:00")
    elif wet:
        rain_from = now.strftime("%H:00") if days_ahead == 0 else "08:00"
    code = CODES[state.weather]
    return {"place": HOME["name"], "unit": "F", "date": day.isoformat(),
            "now": temperature(now) if days_ahead == 0 else None, "conditions": WEATHER_WORDS.get(code, "mixed"),
            "code": code, "high": WARMEST[state.weather], "low": WARMEST[state.weather] - 12,
            "rain_chance": 90 if wet else 60 if state.weather == "overcast" else 5, "rain_from": rain_from,
            "sunrise": SUNRISE, "sunset": SUNSET}

# The demo's weather hour by hour, in the shape of nestor.weather.hourly; any other place gets its real weather
def hourly(setting, temperature_unit="fahrenheit", now=None):
    # Another city's hours
    if not is_home(setting):
        return real_hourly(setting, temperature_unit, now)
    now = datetime.datetime.now()
    this_hour = now.replace(minute=0, second=0, microsecond=0)
    hours = []

    # The next day and a half
    for ahead in range(36):
        moment = this_hour + datetime.timedelta(hours=ahead)
        code = code_at(moment, now)
        hours.append({"time": moment.strftime("%Y-%m-%dT%H:%M"), "temp": temperature(moment),
                      "rain": 85 if code in (CODES["wet"], CODES["storm"], CODES["snow"]) else 5, "code": code})
    return hours

# A made-up train's departure board entry, leaving the first station at a minute of the day
def made_up_train(day, minute, number, from_index, reverse):
    stops = list(reversed(STOPS)) if reverse else STOPS
    start_offset = stops[from_index][2] if not reverse else STOPS[-1][2] - stops[from_index][2]
    first = datetime.datetime.combine(day, datetime.time()) + datetime.timedelta(minutes=minute)
    late = 8 if number % 7 == 3 else 0  # Now and then one runs late
    status = "Cancelled" if number % 23 == 11 else f"{late} MIN LATE" if late else "On Time"
    timed_stops = []

    # Each stop at its minutes along the line
    for code, name, along in stops:
        along = along if not reverse else STOPS[-1][2] - along
        timed_stops.append({"code": code, "name": name,
                            "time": first + datetime.timedelta(minutes=along - start_offset + late)})
    return {"id": str(3800 + number * 2 + (1 if reverse else 0)), "line": "Harbor Line",
            "destination": stops[-1][1], "departs": first, "track": str(1 + number % 2 + (2 if reverse else 0)),
            "minutes_late": late, "status": status, "stops": timed_stops}

# NJ Transit's RailData, made up: the same calls, with a train every 26 minutes each way on one line
class FakeRail:
    # No account needed
    def __init__(self, username=None, password=None):
        pass

    # The made-up stations by code
    def stations(self, now=None):
        return {code: name for code, name, along in STOPS}

    # A station's board: the trains leaving it in the next few hours, both ways
    def departures(self, station_code):
        now = datetime.datetime.now()
        codes = [code for code, name, along in STOPS]

        # Unknown stations have no trains
        if station_code not in codes:
            return []
        index = codes.index(station_code)
        board = []

        # Both directions
        for reverse in (False, True):
            from_index = len(STOPS) - 1 - index if reverse else index
            along = STOPS[-1][2] - STOPS[index][2] if reverse else STOPS[index][2]

            # Every train of the day that leaves here in the next few hours (like the real board, gone once it has left)
            for number, start in enumerate(range(FIRST_TRAIN, LAST_TRAIN, TRAIN_EVERY_MINUTES)):
                leaves = datetime.datetime.combine(now.date(), datetime.time()) + datetime.timedelta(
                    minutes=start + along)

                # Only trains near now
                if now - datetime.timedelta(minutes=1) <= leaves <= now + datetime.timedelta(hours=3):
                    board.append(made_up_train(now.date(), start + along, number, from_index, reverse))
        return sorted(board, key=lambda train: train["departs"])

# Spotify, made up: what John plays shows on the wall's Now playing card, with its progress, but makes no sound
class FakeMusic:
    # Nothing playing at first
    def __init__(self):
        self.song = None
        self.started = 0.0  # When the song started (real seconds, minus any time it was paused)
        self.paused_at = None

    # Always "signed in"
    def signed_in(self):
        return True

    # What's playing, in the shape the wall reads (see nestor.spotify.describe_player)
    @property
    def now(self):
        # Nothing picked yet
        if not self.song:
            return {"playing": False, "track": "", "artists": [], "album": "", "art": "", "progress_ms": 0,
                    "duration_ms": 0, "device": "Laptop"}
        title, artist, album, kind, length = self.song
        elapsed = ((self.paused_at or time.monotonic()) - self.started) * 1000

        # A song that ends moves on to the next one
        if elapsed >= length and not self.paused_at:
            self.next_song()
            return self.now
        return {"playing": self.paused_at is None, "track": title, "artists": [artist], "album": album,
                "art": f"/demo/art/{SONGS.index(self.song)}.svg", "progress_ms": int(elapsed), "duration_ms": length,
                "device": "Laptop"}

    # Start a song from the start
    def start_song(self, song):
        self.song = song
        self.started = time.monotonic()
        self.paused_at = None

    # The next song in the list
    def next_song(self, step=1):
        index = SONGS.index(self.song) if self.song else -1
        self.start_song(SONGS[(index + step) % len(SONGS)])

    # Play what was asked for: a song whose words match, or one picked at random
    def play(self, query="", kind="any", device=""):
        # Nothing named: carry on
        if not query:
            return self.control("resume")
        words = query.lower()
        matches = [song for song in SONGS if any(word in " ".join(song[:4]).lower() for word in words.split())]
        self.start_song(random.choice(matches or SONGS))
        return {"playing": query, "kind": kind if kind != "any" else "playlist"}

    # Pause, resume, next or previous
    def control(self, action):
        # Each action
        if action == "pause" and self.song and not self.paused_at:
            self.paused_at = time.monotonic()
        elif action == "resume" and self.song and self.paused_at:
            self.started += time.monotonic() - self.paused_at
            self.paused_at = None
        elif action == "resume" and not self.song:
            self.next_song()
        elif action in ("next", "previous"):
            self.next_song(1 if action == "next" else -1)
        return {"done": action}

    # What's playing now
    def what_is_playing(self):
        return self.now

    # There's no sound, so John may always listen for a follow-up
    def is_playing(self):
        return False

    # No sound to turn down
    def duck(self):
        pass

    # No sound to turn back up
    def undo_duck(self):
        pass

# A square of album art for a made-up song: two colours from its place in the list, and its first letter
def album_art(index):
    hue = (index * 47) % 360
    title = SONGS[index % len(SONGS)][0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><defs><linearGradient id="g" x1="0" y1="0" '
            f'x2="1" y2="1"><stop offset="0" stop-color="hsl({hue},80%,62%)"/><stop offset="1" '
            f'stop-color="hsl({(hue + 70) % 360},70%,32%)"/></linearGradient></defs><rect width="120" height="120" '
            f'fill="url(#g)"/><text x="60" y="78" font-family="Segoe UI,sans-serif" font-size="54" font-weight="700" '
            f'fill="rgba(255,255,255,.85)" text-anchor="middle">{title[0]}</text></svg>')

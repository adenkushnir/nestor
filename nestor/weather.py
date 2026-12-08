# Weather and sun times from Open-Meteo (free, no key), for the briefing, the wall and the cards alike: one report per
# place, kept for a few minutes, fetched with a few tries, and the last good one used (marked as old) for a few hours
# when a new one can't be had. Places ("Princeton, NJ", a ZIP code, "40.35,-74.66", or a street address with its town)
# are looked up once and remembered in data/location.json.
import datetime
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from nestor.config import DATA_DIR
from nestor.storage import read_json
from nestor.storage import write_json
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
LOCATION_PATH = os.path.join(DATA_DIR, "location.json")
REPORTS_PATH = os.path.join(DATA_DIR, "weather.json")  # The last good report for each place
PLACES_KEPT = 50  # Looked-up places remembered, at most
FRESH_MINUTES = 10  # A report is used this long before Open-Meteo is asked again
RETRY_MINUTES = 5  # After a fetch that failed, the next one waits this long
STALE_HOURS = 3  # The last good report is still used (marked as old) this long after it was fetched
FORECAST_DAYS = 3  # Today, tomorrow and a day to spare for an old report read after midnight
TRIES = 3  # Times one address is asked before giving up
TRY_WAITS = (1, 3)  # Seconds waited before the second and the third try
RETRY_CODES = (429, 500, 502, 503, 504)  # Answers that mean "busy" or "broken for now"
TIMEOUT_SECONDS = 10
RAIN_LIKELY_PERCENT = 50
COORDINATES = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
STREET = re.compile(r"^\d+\s+\D")  # A part that starts like a street address ("12 Main St")
US_STATES = {code: name.replace("_", " ") for code, name in (pair.split("=") for pair in (
    "AL=Alabama AK=Alaska AZ=Arizona AR=Arkansas CA=California CO=Colorado CT=Connecticut DE=Delaware "
    "DC=District_of_Columbia FL=Florida GA=Georgia HI=Hawaii ID=Idaho IL=Illinois IN=Indiana IA=Iowa KS=Kansas "
    "KY=Kentucky LA=Louisiana ME=Maine MD=Maryland MA=Massachusetts MI=Michigan MN=Minnesota MS=Mississippi "
    "MO=Missouri MT=Montana NE=Nebraska NV=Nevada NH=New_Hampshire NJ=New_Jersey NM=New_Mexico NY=New_York "
    "NC=North_Carolina ND=North_Dakota OH=Ohio OK=Oklahoma OR=Oregon PA=Pennsylvania RI=Rhode_Island "
    "SC=South_Carolina SD=South_Dakota TN=Tennessee TX=Texas UT=Utah VT=Vermont VA=Virginia WA=Washington "
    "WV=West_Virginia WI=Wisconsin WY=Wyoming").split())}
WEATHER_WORDS = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
                 51: "drizzly", 53: "drizzly", 55: "drizzly", 56: "freezing drizzle", 57: "freezing drizzle",
                 61: "light rain", 63: "rainy", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
                 71: "light snow", 73: "snowy", 75: "heavy snow", 77: "snowy", 80: "showers", 81: "showers",
                 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
                 96: "thunderstorms with hail", 99: "thunderstorms with hail"}
log = logging.getLogger(__name__)
lock = threading.RLock()  # One fetch at a time, so the wall, the briefing and a card never ask for the same thing twice
places_lock = threading.Lock()  # One change to the remembered places at a time
reports = {}  # The last good report for each place and unit, in memory (data/weather.json has them too)
failures = {}  # The last failed fetch for each place and unit: {"at": when, "problem": why}

# No weather could be had for a place: the reason in plain words
class WeatherError(Exception):
    pass

# Fetch a URL with query parameters and decode the JSON answer, trying a few times with a longer wait before each new
# try; an answer that says the request itself is wrong isn't asked for again
def fetch_json(url, params):
    weather_request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                             headers={"User-Agent": "nestor"})

    # Each try
    for attempt in range(TRIES):
        # A failed try is repeated after a wait; the last one's error goes to the caller
        try:
            with urllib.request.urlopen(weather_request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Only a busy or broken server is worth another try
            if error.code not in RETRY_CODES or attempt == TRIES - 1:
                raise
        except (OSError, ValueError):
            # No connection, no answer in time or a garbled answer: the last try's error stands
            if attempt == TRIES - 1:
                raise
        time.sleep(TRY_WAITS[attempt])

# What went wrong with a fetch, in plain words: "503 Service Unavailable from Open-Meteo", "couldn't reach Open-Meteo"
def problem_text(error):
    # Open-Meteo's own refusals, no answer in time, no connection, an odd answer, then anything else as it says itself
    if isinstance(error, urllib.error.HTTPError):
        return f"{error.code} {error.reason} from Open-Meteo"
    elif isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
        return "Open-Meteo didn't answer in time"
    elif isinstance(error, urllib.error.URLError):
        return f"couldn't reach Open-Meteo ({error.reason})"
    elif isinstance(error, (KeyError, IndexError, TypeError)):
        return f"Open-Meteo's answer wasn't as expected ({type(error).__name__}: {error})"
    return str(error) or type(error).__name__

# The remembered places: what was asked for (in lowercase) → its location. An older file held only the last place.
def read_places():
    saved = read_json(LOCATION_PATH, {})
    saved = saved if isinstance(saved, dict) else {}

    # The old single place becomes the first of many
    if "setting" in saved:
        return {str(saved["setting"]).strip().lower(): saved}
    return saved.get("places") or {}

# Pick the geocoding result in the region named after the comma ("NJ", "New Jersey", "UK"), else the first one
def best_result(results, region):
    region = region.strip().lower()
    wanted = {region, US_STATES.get(region.upper(), "").lower()} - {""}

    # Look for a result whose state, country or country code matches
    for result in results:
        names = {str(result.get(key, "")).lower() for key in ("admin1", "country", "country_code")}

        # The first match wins
        if wanted & names:
            return result
    return None if region else results[0]

# The names worth looking up for a place, each with the region written after it: "Princeton, NJ" is Princeton in NJ,
# and a street address with its town ("12 Main St, Princeton, NJ 08540") is that town, as Open-Meteo knows no streets
def place_tries(setting):
    parts = [part.strip() for part in setting.split(",") if part.strip()]
    tries = [(name, re.sub(r"[\d\s-]+$", "", region)) for name, region in zip(parts, parts[1:])
             if not STREET.match(name) and name.upper() not in US_STATES]
    return tries or [(part, "") for part in parts[-1:]]

# A place as the log may name it: without its street, when it starts with one
def place_label(setting):
    return ", ".join(part.strip() for part in setting.split(",") if not STREET.match(part.strip()))

# Find the latitude and longitude for a place (the home_location setting, or a card's place); raises ValueError if it
# can't be found
def find_location(setting):
    setting = setting.strip()
    match = COORDINATES.match(setting)

    # Coordinates given directly need no lookup
    if match:
        return {"setting": setting, "name": setting, "latitude": float(match.group(1)),
                "longitude": float(match.group(2))}
    saved = read_places().get(setting.lower())

    # Reuse the earlier lookup
    if saved:
        return saved
    tried = []

    # Each name the place could be found under, until one is
    for place_name, region in place_tries(setting):
        results = fetch_json(GEOCODE_URL, {"name": place_name, "count": 20, "language": "en",
                                           "format": "json"}).get("results") or []
        result = best_result(results, region) if results else None

        # The first one found is remembered, with the other places
        if result:
            location = {"setting": setting, "name": f"{result['name']}, "
                        f"{result.get('admin1', result.get('country', ''))}",
                        "latitude": result["latitude"], "longitude": result["longitude"]}
            with places_lock:
                places = read_places()
                places[setting.lower()] = location
                write_json(LOCATION_PATH, {"places": dict(list(places.items())[-PLACES_KEPT:])})
            return location
        tried.append(f"{place_name}, {region}" if region else place_name)
    looked_for = " or ".join(repr(name) for name in tried) or "a place with no name"
    raise ValueError(f"the weather service doesn't know {looked_for}; use 'Town, ST', a ZIP code, or 'lat,lon'")

# Ask Open-Meteo for a place's weather and keep what Nestor uses: the temperature and sky now, each of the next days
# (high, low, rain chance, sun times) and every hour of them (temperature, rain chance in percent, sky)
def fetch_report(setting, temperature_unit, now):
    location = find_location(setting)
    answer = fetch_json(FORECAST_URL, {
        "latitude": location["latitude"], "longitude": location["longitude"], "timezone": "auto",
        "current": "temperature_2m,weather_code", "hourly": "temperature_2m,precipitation_probability,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,weather_code",
        "temperature_unit": temperature_unit, "forecast_days": FORECAST_DAYS})
    daily = answer["daily"]
    hours = answer["hourly"]
    return {"place": location["name"], "unit": "F" if temperature_unit == "fahrenheit" else "C",
            "fetched": now.isoformat(timespec="seconds"), "now_time": answer["current"]["time"],
            "now": round(answer["current"]["temperature_2m"]), "code": answer["current"]["weather_code"],
            "days": [{"date": date, "code": code, "high": round(high), "low": round(low), "rain_chance": chance,
                      "sunrise": sunrise[11:16], "sunset": sunset[11:16]}
                     for date, code, high, low, chance, sunrise, sunset in zip(
                         daily["time"], daily["weather_code"], daily["temperature_2m_max"],
                         daily["temperature_2m_min"], daily["precipitation_probability_max"], daily["sunrise"],
                         daily["sunset"])],
            "hours": [{"time": moment, "temp": round(temp), "rain": rain or 0, "code": code}
                      for moment, temp, rain, code in zip(hours["time"], hours["temperature_2m"],
                                                          hours["precipitation_probability"], hours["weather_code"])
                      if temp is not None]}

# The name a place's report is kept under: the place as asked for and the unit
def report_key(setting, temperature_unit):
    return f"{setting.strip().lower()}|{temperature_unit}"

# When a report was fetched
def fetched_at(found):
    return datetime.datetime.fromisoformat(found["fetched"])

# The last good report for a place: from memory, else data/weather.json (so a restart doesn't lose it); None for none
def kept_report(key):
    # Read data/'s copy the first time
    if key not in reports:
        reports[key] = read_json(REPORTS_PATH, {}).get(key)
    return reports[key]

# Keep a good report in memory and in data/weather.json, with the other places' that are still of use
def keep_report(key, found, now):
    oldest = (now - datetime.timedelta(hours=STALE_HOURS)).isoformat(timespec="seconds")
    saved = {name: other for name, other in read_json(REPORTS_PATH, {}).items()
             if isinstance(other, dict) and other.get("fetched", "") >= oldest}
    reports[key] = saved[key] = found
    failures.pop(key, None)
    write_json(REPORTS_PATH, saved)

# A place's weather report, shared by the briefing, the wall and the cards: the one fetched in the last few minutes,
# else a new one (force asks for a new one whatever there is), else the last good one of the last few hours with
# "stale" set and "problem" saying why it couldn't be renewed. Raises WeatherError (with the reason) when there's none.
def report(setting, temperature_unit="fahrenheit", now=None, force=False):
    now = now or datetime.datetime.now()
    key = report_key(setting, temperature_unit)

    # One fetch at a time: whoever asks meanwhile waits and gets the same report
    with lock:
        found = kept_report(key)
        age = abs(now - fetched_at(found)) if found else None
        failed = failures.get(key)

        # A report of the last few minutes is used as it is
        if found and not force and age < datetime.timedelta(minutes=FRESH_MINUTES):
            return dict(found, stale=False, problem="")

        # Ask Open-Meteo, unless it failed a moment ago (so a broken connection isn't tried on every look)
        if force or not failed or abs(now - failed["at"]) >= datetime.timedelta(minutes=RETRY_MINUTES):
            # A failed fetch is noted and the last good report is used instead
            try:
                found = fetch_report(setting, temperature_unit, now)
                keep_report(key, found, now)
                return dict(found, stale=False, problem="")
            except Exception as error:
                failed = failures[key] = {"at": now, "problem": problem_text(error)}
                log.warning("No new weather for %s: %s", place_label(setting), failed["problem"])

        # The last good report will do for a few hours, marked as old
        if found and age < datetime.timedelta(hours=STALE_HOURS):
            return dict(found, stale=True, problem=failed["problem"])
        raise WeatherError(failed["problem"])

# The time at the place right now, from the time it was there when its report was fetched
def place_now(found, now):
    return datetime.datetime.fromisoformat(found["now_time"]) + (now - fetched_at(found))

# A clock time as the wall writes it: "2:10 PM"
def clock_text(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"

# The weather today (or days_ahead days from now) as JSON-ready data: now (today only), high, low, conditions, when
# rain is likely, sunrise and sunset. An old report used because a new one couldn't be had has "stale" set, with
# "as_of" ("2:10 PM", when it was fetched) and "problem" (why). Raises WeatherError when there's nothing to go on.
def forecast(setting, temperature_unit="fahrenheit", days_ahead=0, now=None):
    now = now or datetime.datetime.now()
    found = report(setting, temperature_unit, now)
    there = place_now(found, now)
    day_text = (there.date() + datetime.timedelta(days=days_ahead)).isoformat()
    day = next((day for day in found["days"] if day["date"] == day_text), None)

    # An old report may not reach the day asked for
    if not day:
        raise WeatherError(found["problem"] or "the forecast doesn't reach that day")
    from_hour = there.strftime("%Y-%m-%dT%H") if days_ahead == 0 else day_text + "T00"  # Today: from now on
    # The first hour of the day (from now on, for today) with a good chance of rain
    rain_from = next((hour["time"][11:16] for hour in found["hours"] if hour["time"][:10] == day_text and
                      hour["time"][:13] >= from_hour and hour["rain"] >= RAIN_LIKELY_PERCENT), None)
    code = found["code"] if days_ahead == 0 else day["code"]  # Today has the sky right now
    return {"place": found["place"], "unit": found["unit"], "date": day_text,
            "now": found["now"] if days_ahead == 0 else None, "conditions": WEATHER_WORDS.get(code, "mixed"),
            "code": code, "high": day["high"], "low": day["low"], "rain_chance": day["rain_chance"],
            "rain_from": rain_from, "sunrise": day["sunrise"], "sunset": day["sunset"], "fetched": found["fetched"],
            "stale": found["stale"], "as_of": clock_text(fetched_at(found)) if found["stale"] else None,
            "problem": found["problem"]}

# The forecast hour by hour from this hour on, for the wall's weather screen: a list of {"time": "2026-11-20T15:00",
# "temp": 61, "rain": 20, "code": 3} (rain is the chance in percent)
def hourly(setting, temperature_unit="fahrenheit", now=None):
    now = now or datetime.datetime.now()
    found = report(setting, temperature_unit, now)
    this_hour = place_now(found, now).strftime("%Y-%m-%dT%H")
    return [hour for hour in found["hours"] if hour["time"][:13] >= this_hour]

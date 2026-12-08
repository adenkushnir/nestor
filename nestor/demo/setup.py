# Switches Nestor into the laptop demo: the demo clock, made-up weather, trains, music and Datebook in place of the
# real ones (called once at start when config.yaml has demo: true)
import logging
from nestor import spotify
from nestor import trains
from nestor import wall
from nestor import weather
from nestor.demo import clock
from nestor.demo import fakes
from nestor.demo import seed
NEVER_KEEP_MINUTES = -10 ** 7
log = logging.getLogger(__name__)
LIGHT_TOOLS = ("set_lights", "preview_mood", "adjust_mood", "save_mood", "list_moods", "lights_status", "use_mood",
               "mood_asks_colors", "delete_mood")

# Start the demo clock first, so everything after it already runs on the demo's time
def start_clock():
    clock.start()

# Put the made-up sources in place of the real ones; settings is config.yaml, for the home that gets the made-up weather
def use_fakes(settings):
    fakes.home_setting = str(settings.get("home_location") or "")
    weather.forecast = fakes.forecast
    weather.hourly = fakes.hourly
    weather.find_location = fakes.find_location
    trains.RailData = fakes.FakeRail
    # The wall never keeps an old answer (a keep time below zero, as the demo clock can also jump back): a picked
    # weather shows at its next look, and so does the board after the clock jumps
    wall.WEATHER_MINUTES = NEVER_KEEP_MINUTES
    wall.TRAIN_MINUTES = NEVER_KEEP_MINUTES
    spotify.music = fakes.FakeMusic()

    # Modules that took their own copy of RailData get the made-up one too
    for module_name in ("nestor.server", "nestor.john"):
        module = __import__(module_name, fromlist=["RailData"])
        module.RailData = fakes.FakeRail
    seed.start()
    log.info("Demo: made-up weather, trains, music and Datebook are in place")

# John's tools without the lights, which aren't here
def without_lights(definitions):
    return [definition for definition in definitions if definition.get("name") not in LIGHT_TOOLS]

# John's instructions without the parts about the lights
def prompt_without_lights(prompt):
    lines = prompt.split("\n")
    return "\n".join(line for line in lines if not line.startswith(("- Lights:", "blue steady light", "- The lights",
                                                                    "- Moods:")) and "LIGHT_GROUPS" not in line)

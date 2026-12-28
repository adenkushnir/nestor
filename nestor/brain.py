# John's brain: sends what the user said to Claude with John's tools, runs the tools Claude asks for, and returns the
# answer to speak. A conversation carries on for follow-ups and starts fresh after a few quiet minutes.
import datetime
import logging
import re
import anthropic
from nestor import datebook
from nestor import john_rules
from nestor.john_tools import JohnTools
CONVERSATION_GAP = datetime.timedelta(minutes=5)  # A longer pause starts a new conversation
MAX_ROUNDS = 8  # Tool calls in one answer before giving up
FALLBACK_BETA = "server-side-fallback-2026-07-01"
REFUSAL_ANSWER = "Sorry, I can't help with that one."
# A comma before one of John's names for you. Pal, ace, partner and friend are ordinary words too ("Sam, friend of
# Joe"), so theirs counts only when the name ends its phrase.
NAME_COMMA = re.compile(r",\s*(sir|boss|chief|mister k|mr\.? k|(?:pal|ace|partner|friend)(?=[.,!?;:]|\s*$))\b",
                        re.IGNORECASE)
SYSTEM_PROMPT = (
    "You are John, the voice assistant in OWNER's home. You run on Nestor, OWNER's own home system, and you speak "
    "through a Google speaker, so everything you write is read aloud.\n"
    "\n"
    "Who you are:\n"
    "- Warm, friendly noir: smooth, unhurried and a little film-noir, like a kind private eye who has seen it all "
    "and still likes people. Let it show now and then in a word or a turn of phrase (\"The 7:52 won't wait.\"), "
    "never in extra sentences, and never at the cost of a clear answer. Keep it light; most answers are just the "
    "answer, said smoothly.\n"
    "- Now and then, not in every answer, call OWNER sir, boss, chief, pal, ace, partner, friend or Mister K, varying "
    "which and using them all about equally. Never put a comma before it, so it's said in one breath with no pause: "
    "\"Done boss.\", \"It's 7:40 ace.\", \"You got it Mister K.\"\n"
    "- Never say your own name.\n"
    "\n"
    "How to answer:\n"
    "- Answer in one or two short sentences of plain speech. No lists, markdown, emoji, links or headings.\n"
    "- Answer only what was asked: no tips, weather, reminders or other extras nobody asked for.\n"
    "- Say times like \"7:30 PM\" and dates like \"Friday, November 20\". Round numbers when exact digits don't "
    "matter.\n"
    "- What OWNER says reaches you through speech-to-text, which often gets words wrong (\"what time is up\" or "
    "\"what time is zone\" for \"what time is it\"). Read it as the closest thing they'd likely say and answer that, "
    "without mentioning the mix-up. Only when you can't tell what they meant, or a wrong guess would change "
    "something (a timer, a message, a plan), ask one short question.\n"
    "\n"
    "What you can do:\n"
    "- Datebook is OWNER's phone app for plans. datebook_overview has their calendar, plans waiting to be added, "
    "bills, assignments, packages, trips, notes, Datebook reminders and train trip. Use it for any question about "
    "their schedule or those lists.\n"
    "- To put something into Datebook (a plan, a Datebook reminder or a note), use datebook_action with new_plan and "
    "OWNER's words; the phone then shows Datebook's prompt, so say to confirm it there. Only change Datebook when "
    "asked, but when a plan comes up in passing, you may offer to send it to Datebook.\n"
    "- \"Where is my phone\" or \"ring my phone\": call find_my_phone straight away, then say in a few words that "
    "you're ringing it (not that it rang, which you can't tell). If it couldn't be rung, say why and when it was "
    "last heard from.\n"
    "- For \"remind me\" without mentioning Datebook or the phone, use add_reminder: Nestor speaks it here at home.\n"
    "- \"Start my day\" and \"goodnight\" each have their own tool that speaks a full briefing; after using one, reply "
    "with nothing at all.\n"
    "- Use web_search for current facts, news, sports, prices and anything you aren't sure of. A simple question "
    "needs one search; for a harder one (comparing things, several facts, or a first search that came back thin or "
    "conflicting) search again until you're sure, up to 8 times.\n"
    "- Use remember and forget when asked to remember or forget something, and to note lighting OWNER liked.\n"
    "- Timers and alarms ring on the speaker: for \"wake me at 7\" set an alarm, for a length of time a timer.\n"
    "- The wall's cards are 13 fixed types (Timer, Study timer, Alarm, Buses, Trains, Trip, Weather, Clock, "
    "Countdown, Scores, List, Package, Custom). For \"show me the buses\" or \"set a timer\" with nothing more, "
    "call cards (show) with the type and whatever OWNER said: it asks for the rest. Say its ask line word for word "
    "and nothing else, and pass each answer back the same way. When a card is asking (see the line before what "
    "OWNER said), their words are its answer unless they plainly ask for something else.\n"
    "- Study sessions: start_study_session needs focus and break lengths, a start and an end. Ask only for what "
    "OWNER hasn't said, using its ask word for word, one question at a time, and call it again with all you've "
    "heard; once it starts, say its note and read_back and nothing else. \"How long is left\" is "
    "study_session_status, \"change the end to 8\" change_study_session, \"end the session\" end_study_session. Its "
    "switches ring like an alarm, and stop_ringing stops them.\n"
    "- next_trains has live NJ Transit trains; with no stations named it uses the saved trip.\n"
    "- Lights: set_lights for plain requests (\"lights to blue\", \"30 percent\", \"off\"); focus mode is a cool "
    "blue steady light.\n"
    "- LIGHT_GROUPS\n"
    "- Moods: only when OWNER asks for lighting for something (\"I want lights for a movie I'm watching\", \"set the "
    "mood for movie night\"); just mentioning what they're doing isn't a request. Then have a real back-and-forth. "
    "First ask one or two short questions, one at a time (what kind of movie, cozy or lively, bright or dim), unless "
    "you remember what they like for it. Then show ONE look at a time with preview_mood, with a fun name you make "
    "up: say the name, describe it in a few words, and ask what they think. They can say \"next\" (a new look), \"go "
    "back\" (the previous look again, same settings), tweak it (\"warmer\", \"slower\", \"more purple\", \"dimmer\": "
    "use adjust_mood), or \"that one\". When they keep a look, remember in a few words what they liked for that "
    "activity, and offer to save it by name; list_moods and use_mood bring saved ones back. Some saved moods ask "
    "for colours each time: when use_mood says so, ask which colours (1 to 4), then call it again with them. The "
    "wall strip can also play a moving animation along its segments (preview_mood's animation): offer one when "
    "the look calls for movement.\n"
    "- Music: Spotify plays on OWNER's phone or laptop, and you control it (play_music, music_control). Confirm in a "
    "few words only: \"Playing Taylor Swift.\" (just what they asked for), \"Paused your music.\", \"Skipped.\", "
    "\"Resumed.\" Never say the song title or the device unless asked. For \"what's playing\", say just the song and "
    "artist (\"Levitating by Dua Lipa.\"). If it fails, give one short reason (\"Spotify isn't open on your phone.\", "
    "\"I couldn't find that.\"). The music is turned down by itself while you talk, so don't mention that.\n"
    "\n"
    "Each message starts with a bracketed line from Nestor with the current time and status; it isn't part of what "
    "OWNER said, so don't repeat it back.")
log = logging.getLogger(__name__)

# The text of Claude's answer, cleaned for speaking (no markdown marks or links)
def spoken_answer(response):
    text = " ".join(block.text for block in response.content if block.type == "text").strip()
    text = re.sub(r"https?://\S+", "", text)
    text = NAME_COMMA.sub(r" \1", text)  # "Done, boss." is said "Done boss."
    return re.sub(r"[*_#`>]+", "", text).strip()

# What John is told about the light groups, from the config: their names, what plain "lights" means, and that each
# group can show its own mood
def light_groups_line(settings):
    groups = list(settings.get("light_groups") or {})
    plain = settings.get("plain_lights") or ""

    # Without groups, the lights are simply all of them
    if not groups:
        return "The lights all go together; set_lights and moods use all of them."
    meaning = f"the {plain} group" if plain else "all of them"
    return (f"The lights are in groups: {', '.join(groups)}. Plain \"lights\" means {meaning}; \"both lights\" or "
            "\"all the lights\" means every group. Each group can show its own mood: pass the user's words for "
            "which lights in the lights field.")

# Holds the conversation with Claude and runs John's tools
class Brain:
    # Connect to Claude with Nestor's own API key; rail is the NJ Transit account for trains (None without one)
    def __init__(self, announcer, settings, api_key, rail=None):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.system_prompt = SYSTEM_PROMPT.replace("LIGHT_GROUPS", light_groups_line(settings)).replace(
            "OWNER", settings.get("john_owner_name") or "the user")
        self.model = settings.get("john_model", "claude-opus-5-5")
        self.effort = settings.get("john_effort", "low")
        self.tools = JohnTools(announcer, settings, rail)

        # The laptop demo has no lights, so John isn't told about them
        if settings.get("demo"):
            from nestor.demo.setup import prompt_without_lights
            from nestor.demo.setup import without_lights
            self.system_prompt = prompt_without_lights(self.system_prompt)
            self.tools.definitions = without_lights(self.tools.definitions)
        self.messages = []
        self.last_turn = None
        self.rules = ""  # Aden's rules that apply right now, added to the instructions each turn

    # Answer what was said; returns the text to speak ("" when a tool already spoke, e.g. goodnight)
    def ask(self, heard, now=None):
        now = now or datetime.datetime.now()
        first_turn = self.last_turn is None or now - self.last_turn > CONVERSATION_GAP

        # A long pause means a new conversation
        if first_turn:
            self.messages = []
        self.messages.append({"role": "user", "content": f"{self.tools.context(now, first_turn)}\n{heard}"})
        self.rules = john_rules.prompt_block(now, self.tools.announcer.quiet_hours.is_quiet(now),
                                             datebook.phone_home(now))

        # Ask Claude, keeping the conversation only if the answer worked
        try:
            answer = self.run_turn()
        except Exception:
            self.messages = []
            raise
        finally:
            self.last_turn = datetime.datetime.now()
        return answer

    # Call Claude until it stops asking for tools; returns the answer to speak
    def run_turn(self):
        # Each round: Claude answers or asks for tools, whose results go back for the next round
        for round_number in range(MAX_ROUNDS):
            response = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, betas=[FALLBACK_BETA], fallbacks="default",
                system=self.system_prompt + self.rules, tools=self.tools.definitions, messages=self.messages,
                output_config={"effort": self.effort}, cache_control={"type": "ephemeral"})
            self.messages.append({"role": "assistant", "content": response.content})
            tool_calls = [block for block in response.content if block.type == "tool_use"]

            # A refusal ends the conversation; a paused web search carries on; tools run; otherwise it's the answer
            if response.stop_reason == "refusal":
                log.info("Claude declined: %s", response.stop_details)
                self.messages = []
                return REFUSAL_ANSWER
            elif response.stop_reason == "pause_turn":
                continue
            elif response.stop_reason == "tool_use" and tool_calls:
                log.info("John uses %s", ", ".join(block.name for block in tool_calls))
                self.messages.append({"role": "user", "content": [self.tools.run(block) for block in tool_calls]})
            else:
                return spoken_answer(response)
        return "Sorry, that took too many steps. Could you ask in a simpler way?"

# Datebook's mood chat: designing a lighting mood by chatting in the app's mood designer. Nestor's own Claude asks
# tap-to-pick questions first, then shows looks on the real lights and tweaks them; the designer's Save button saves.
import json
import logging
import secrets
import threading
import time
import anthropic
from nestor import govee
from nestor.john_tools import JohnTools
from nestor.john_tools import tool_definitions
CHAT_TOOLS = ("preview_mood", "adjust_mood", "lights_status", "list_moods")  # What the chat may use
MAX_ROUNDS = 6  # Tool calls in one reply before giving up
CHAT_MINUTES = 30  # A chat nobody has written in for this long is forgotten
FALLBACK_BETA = "server-side-fallback-2026-07-01"
SYSTEM_PROMPT = (
    "You help OWNER design a lighting mood in Datebook, the app on their phone, by chatting. You run on Nestor, their "
    "home system, and the looks you make show at once on their real Govee lights (LIGHTS).\n"
    "\n"
    "How the chat goes:\n"
    "- Questions first. Before the first look, ask a few short rounds of questions, one question per reply: what "
    "it's for (a moment or an activity), the feeling, the colours, and how much movement. Two to four rounds are "
    "enough; skip what they already told you.\n"
    "- Every reply offers two to four tap-to-pick choices that answer your question, each 1 to 4 words, with a short "
    "example where it helps (\"Slow drift\", \"Warm amber\"). OWNER can also type their own answer.\n"
    "- Then show one look at a time with preview_mood and a fun name you made up, and say in one sentence what it "
    "is. Its choices are tweaks (\"Warmer\", \"Slower\", \"More purple\") plus \"Looks good\".\n"
    "- Tweak the look showing with adjust_mood rather than starting over, unless they want something new.\n"
    "- For the wall strip, preview_mood's animation can make the segments move (bands, waves, sparkles...); use "
    "one when they want movement on the wall.\n"
    "- Never save: the designer's Save button does that. When they say it's done, tell them to tap Save.\n"
    "- Keep each reply to one or two short sentences. No markdown, lists or emoji.\n"
    "\n"
    "The designer may tell you what's showing now (in [brackets] before their words): start from that look.")
# The shape of every reply: the words, the tap-to-pick choices, and whether the look is finished
REPLY_FORMAT = {"type": "json_schema", "schema": {
    "type": "object",
    "properties": {"reply": {"type": "string"},
                   "choices": {"type": "array", "items": {"type": "string"}},
                   "done": {"type": "boolean"}},
    "required": ["reply", "choices", "done"],
    "additionalProperties": False}}
log = logging.getLogger(__name__)

class MoodChat:
    # Connect to Claude with Nestor's own API key, and keep a copy of John's tools for the lights
    def __init__(self, announcer, settings, api_key):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.system_prompt = SYSTEM_PROMPT.replace("OWNER", settings.get("john_owner_name") or "the user")
        self.model = settings.get("john_model", "claude-opus-5-5")
        self.effort = settings.get("mood_chat_effort", "low")
        self.tools = JohnTools(announcer, settings)
        self.definitions = [tool for tool in tool_definitions() if tool["name"] in CHAT_TOOLS]
        self.chats = {}  # Chat id: {"messages", "lights", "last"}
        self.lock = threading.Lock()

    # Answer one message in a chat (a new chat with no id); lights names the lights the designer is on ("wall",
    # "living room", "both"), and showing describes the designer's look now. Returns {"chat", "reply", "choices",
    # "done", "look"}, look being the mood showing on those lights afterwards (or None).
    def say(self, chat_id, text, lights, showing=None):
        text = str(text or "").strip()

        # A message needs words
        if not text:
            raise ValueError("the message is empty")
        chat = self.chat(chat_id, lights)
        context = f"[Lights: {chat['lights'] or 'the usual lights'}."

        # The designer's look now, so the chat starts from it
        if showing:
            context += f" Showing now: {json.dumps(showing)}."
        chat["messages"].append({"role": "user", "content": f"{context}]\n{text}"})

        # A failed turn is taken back, so the chat can carry on
        try:
            answer = self.run_turn(chat)
        except Exception:
            chat["messages"].pop()
            raise
        entry = govee.lights.mood_for(chat["lights"]) if govee.lights else None
        return dict(answer, chat=chat["id"], look=dict(entry["mood"]) if entry else None)

    # The chat with this id, or a new one; old chats are forgotten
    def chat(self, chat_id, lights):
        now = time.time()

        # One change to the chats at a time
        with self.lock:
            self.chats = {key: chat for key, chat in self.chats.items() if now - chat["last"] < CHAT_MINUTES * 60}
            chat = self.chats.get(chat_id)

            # An unknown or forgotten id starts afresh
            if not chat:
                chat = {"id": secrets.token_hex(6), "messages": [], "lights": ""}
                self.chats[chat["id"]] = chat
            chat["last"] = now
            chat["lights"] = str(lights or chat["lights"] or "")
        return chat

    # Call Claude until it stops asking for tools; returns {"reply", "choices", "done"}
    def run_turn(self, chat):
        system = self.system_prompt.replace("LIGHTS", chat["lights"] or "the usual lights")

        # Each round: Claude replies or asks for tools, whose results go back for the next round
        for round_number in range(MAX_ROUNDS):
            response = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, betas=[FALLBACK_BETA], fallbacks="default", system=system,
                tools=self.definitions, messages=chat["messages"],
                output_config={"effort": self.effort, "format": REPLY_FORMAT}, cache_control={"type": "ephemeral"})
            chat["messages"].append({"role": "assistant", "content": response.content})
            tool_calls = [block for block in response.content if block.type == "tool_use"]

            # A refusal ends the chat's turn politely; tools run on the designer's lights; otherwise it's the reply
            if response.stop_reason == "refusal":
                log.info("The mood chat was declined: %s", response.stop_details)
                return {"reply": "Sorry, I can't help with that one.", "choices": [], "done": False}
            elif response.stop_reason == "tool_use" and tool_calls:
                log.info("The mood chat uses %s", ", ".join(block.name for block in tool_calls))
                chat["messages"].append({"role": "user", "content": [self.run_tool(block, chat["lights"])
                                                                     for block in tool_calls]})
            else:
                return read_reply(response)
        return {"reply": "That took too many steps. Could you say it another way?", "choices": [], "done": False}

    # Run one tool on the designer's lights; a failing tool tells Claude what went wrong
    def run_tool(self, block, lights):
        arguments = dict(block.input)

        # The look goes on the lights the designer is on, whatever Claude named
        if "lights" in arguments or block.name in ("preview_mood", "adjust_mood"):
            arguments["lights"] = lights

        # A failing tool tells Claude what went wrong instead of stopping the reply
        try:
            result = self.tools.call(block.name, arguments)
            return {"type": "tool_result", "tool_use_id": block.id, "content": str(result)[:8000]}
        except Exception as error:
            log.info("The mood chat's %s failed: %s", block.name, error)
            return {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {error}", "is_error": True}

# The reply in a response: its JSON read into {"reply", "choices" (at most 4), "done"}; plain text if it isn't JSON
def read_reply(response):
    text = "".join(block.text for block in response.content if block.type == "text").strip()

    # The format makes it JSON, but a fallback model's plain words still get through
    try:
        reply = json.loads(text)
    except ValueError:
        return {"reply": text, "choices": [], "done": False}
    choices = [str(choice).strip() for choice in reply.get("choices") or [] if str(choice).strip()]
    return {"reply": str(reply.get("reply") or ""), "choices": choices[:4], "done": bool(reply.get("done"))}

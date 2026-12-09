# Claude Code hook: tells John's office on the wall what each Claude Code session is doing (working, needs you, done,
# gone), so John types while Claude works, his phone rings when Claude asks, and he says so when a long turn is done.
# Runs on the UserPromptSubmit, PreToolUse (AskUserQuestion), PostToolUse, Notification, Stop and SessionEnd events. It
# prints nothing and never fails, so it can't get in Claude Code's way.
import json
import os
import re
import sys
import time
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(PROJECT_DIR, "data", "claude_turns")
STALE_SECONDS = 24 * 60 * 60
POST_SECONDS = 3  # How long the office gets to answer
ASKING = ("permission_prompt", "elicitation_dialog")  # Notifications that mean Claude waits for you

# File holding the state a session last told the office
def state_path(session_id):
    safe_id = re.sub(r"[^A-Za-z0-9-]", "", session_id) or "unknown"
    return os.path.join(STATE_DIR, f"{safe_id}.txt")

# The state a session last told the office ("" if none)
def last_state(session_id):
    # A session not heard from before has no file
    try:
        with open(state_path(session_id), encoding="utf-8") as state_file:
            return state_file.read().strip()
    except OSError:
        return ""

# Tidy away the states of sessions that ended long ago
def remove_stale():
    os.makedirs(STATE_DIR, exist_ok=True)

    # Each leftover in turn
    for file_name in os.listdir(STATE_DIR):
        file_path = os.path.join(STATE_DIR, file_name)

        # Only files older than a day go
        if time.time() - os.path.getmtime(file_path) > STALE_SECONDS:
            os.remove(file_path)

# Tell the office a session's state ("working", "needs" with what Claude asks, "done" or "gone") and remember it
def tell_office(event, state, question=""):
    # Nestor's own modules are only loaded here, so the many events with nothing to tell stay quick
    sys.path.insert(0, PROJECT_DIR)
    from nestor.client import post_to_nestor
    from nestor.config import load_config
    from nestor.spoken import spoken_project
    settings = load_config()
    session_id = str(event.get("session_id", ""))
    news = {"session": session_id, "project": spoken_project(event.get("cwd") or os.getcwd(), settings),
            "state": state, "question": question}

    # John only speaks about a finished turn that took a while (claude_min_minutes, 1 by default)
    if state == "done":
        news["min_seconds"] = float(settings.get("claude_min_minutes", 1)) * 60
    os.makedirs(STATE_DIR, exist_ok=True)

    # A closed session's file goes; any other state is kept for the next event
    if state == "gone":
        if os.path.exists(state_path(session_id)):
            os.remove(state_path(session_id))
    else:
        with open(state_path(session_id), "w", encoding="utf-8") as state_file:
            state_file.write(state)
    post_to_nestor("/office/session", news, timeout=POST_SECONDS)

# What Claude asks with its question tool: the first question's words
def asked(event):
    questions = (event.get("tool_input") or {}).get("questions") or [{}]
    return str(questions[0].get("question") or "")

# React to one hook event from Claude Code
def handle(event):
    session_id = str(event.get("session_id", ""))
    event_name = event.get("hook_event_name")
    before = last_state(session_id)

    # A new prompt starts the work; a question or a permission ask needs you; a finished tool means Claude is working
    # again (you answered, or a background task woke it); stopping is done; a closed session is gone
    if event_name == "UserPromptSubmit":
        remove_stale()
        tell_office(event, "working")
    elif event_name == "PreToolUse" and event.get("tool_name") == "AskUserQuestion":
        tell_office(event, "needs", asked(event))
    elif event_name == "Notification" and event.get("notification_type") in ASKING and before != "needs":
        tell_office(event, "needs", str(event.get("message") or ""))  # A question already up keeps its own words
    elif event_name == "Notification" and event.get("notification_type") == "idle_prompt" and before == "working":
        tell_office(event, "gone")  # Waiting at the prompt with no Stop: the turn was interrupted
    elif event_name == "PostToolUse" and before != "working":
        tell_office(event, "working")
    elif event_name == "Stop":
        tell_office(event, "done")
    elif event_name == "SessionEnd":
        tell_office(event, "gone")

# Read the event from standard input and handle it, swallowing every error
def main():
    # Whatever goes wrong (Nestor not running, bad input), the hook stays silent and succeeds
    try:
        handle(json.load(sys.stdin))
    except Exception:
        pass
    sys.exit(0)

# Run only when started by Claude Code
if __name__ == "__main__":
    main()

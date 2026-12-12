# John's lines in his office, all said out loud on the speaker: Claude's news (it needs you, it finished), his report
# when he's tapped, a line about one session, the lamp, the phone, and the odd things his radio comes out with.
import random
from nestor.spoken import spoken_duration
RADIO = [
    "This is W J O N, the voice of the fourth floor. Stay tuned, or don't. I get paid either way.",
    "And now the weather. Rain. It has been rain since nineteen forty six.",
    "Tonight's serial: The Case of the Missing Semicolon. Sponsored by nobody.",
    "A flash from the wire. A man in this very city has finished his to-do list. Authorities are skeptical.",
    "At the tone, the time will be {time}. There is no tone. Budget cuts.",
    "You're listening to Music To Stare Out Of Windows By. Up next, forty minutes of saxophone.",
    "Sports. The home team lost. The away team also lost. It was that kind of night.",
    "This program is brought to you by coffee. Coffee: because the case won't crack itself.",
    "Police are looking for a bug last seen in production. It is considered armed and intermittent.",
    "Traffic. There's a jam on the corner of Fifth and Main. It's strawberry.",
    "Lonely hearts. Tall hare, grey coat, good listener, seeks a quiet evening and a closed case.",
    "The stock report. Carrots are up. Everything else, who's asking.",
    "We interrupt this silence to bring you more silence.",
    "A word from our sponsor. Hat. It's a hat. You put it on your head.",
    "The late news. Nothing happened. More on that as it doesn't develop.",
    "That was the Rainy Night Orchestra with Drip, Drip, Drip. A classic.",
    "Tonight on Detective Theatre: the butler did it. Sorry. We're short on time.",
    "A public notice. Whoever left their umbrella at the precinct, it's evidence now.",
    "Horoscope for hares. A tall stranger will tap your radio. Humour them.",
    "This is the midnight desk. It's not midnight, but the desk doesn't know that.",
    "Listener mail. Dear radio, please play something cheerful. No.",
    "Coming up: an hour of a man typing. Critics call it gripping.",
    "Science corner. Researchers confirm the rain is wet. Back to you, me.",
    "Don't touch that dial. Seriously. It's the only one I've got."
]
NEEDS = ["Phone's for you boss. It's Claude, about {project}.", "Boss, Claude's on the line. Something about {project}.",
         "Claude needs a word chief. {project}.", "Line one's for you Mister K. Claude, about {project}.",
         "Claude's asking for you pal. It's {project}.", "Pick up ace. Claude's stuck on {project}.",
         "Claude could use you partner. {project}.", "You're wanted friend. Claude, about {project}."]
DONE = ["{project}'s done sir.", "Case closed chief. {project} is finished.", "Claude wrapped up {project} boss.",
        "{project}'s all yours Mister K.", "That's a wrap on {project} pal.", "Claude cracked {project} ace.",
        "{project}'s in the bag partner.", "Good news friend. {project} is finished."]
WORKING = ["Claude's on {project} chief. {time} in.", "Still working {project} boss. {time} so far.",
           "Claude's hard at {project} Mister K. {time} in.", "Still on {project} pal. {time} and counting.",
           "Claude's digging into {project} partner. {time} so far."]
FINISHED = ["{project}'s done sir. Finished at {time}.", "{project} closed at {time} chief.",
            "{project} wrapped at {time} ace.", "{project}'s finished friend. It was {time}."]
QUIET = ["Nothing running boss. Claude's gone home.", "Quiet night chief. Not a case on the desk.",
         "Not a thing Mister K. Claude's off the clock.", "All quiet pal. Even the phone's bored.",
         "Slow night partner. Nothing doing."]
QUIET_AFTER = ["All quiet sir. {project} closed at {time}.", "Nothing open boss. Last one out was {project}, at {time}.",
               "Nothing doing ace. {project} wrapped at {time}.", "All clear friend. {project} closed at {time}."]
LAMP = ["I do my best thinking in the dark boss.", "Saves on the electric bill chief.", "Easy on the eyes sir.",
        "Never liked the spotlight Mister K.", "Sets the mood partner."]
NOBODY = ["Nobody on the line boss.", "Just the dial tone chief.", "Wrong number pal.", "Line's dead ace.",
          "They hung up friend."]
radio_left = []  # The radio lines not heard yet in this round (each is said once before any comes again)

# One of a few ways to say something, with its blanks filled in
def one_of(lines, **blanks):
    return random.choice(lines).format(**blanks)

# The radio's next line: a random one, never the same twice until all have been heard
def radio_line(clock):
    # A new round starts once every line has been heard
    if not radio_left:
        radio_left.extend(random.sample(RADIO, len(RADIO)))
    return radio_left.pop().format(time=clock)

# Claude's news as it happens: it needs you in a project, or it finished one (with how long the turn took, past a
# minute)
def news_line(state, project, seconds=0):
    # Needing you, or done
    if state == "needs":
        return one_of(NEEDS, project=project)
    took = f" Took {spoken_duration(seconds)}." if seconds >= 60 else ""
    return one_of(DONE, project=project) + took

# A line about one session: what Claude is on and for how long, that it waits for you, or when it finished
def session_line(state, project, seconds, clock):
    # Each state has its own lines
    if state == "working":
        return one_of(WORKING, project=project, time=spoken_duration(seconds))
    elif state == "needs":
        return one_of(NEEDS, project=project)
    return one_of(FINISHED, project=project, time=clock)

# John's report when nothing runs: the last thing that closed today (project and its time), or a dry line
def quiet_line(project="", clock=""):
    return one_of(QUIET_AFTER, project=project, time=clock) if project else one_of(QUIET)

# What Claude asks, read out when the phone is picked up
def question_line(project, question):
    return f"Claude, on {project}. {question}" if question else f"Claude needs you at the PC boss. {project}."

# The lamp going off
def lamp_line():
    return one_of(LAMP)

# The phone with nobody on it
def nobody_line():
    return one_of(NOBODY)

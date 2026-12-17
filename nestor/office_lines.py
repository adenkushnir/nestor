# John's lines in his office, all said out loud on the speaker: Claude's news (it needs you, it finished), his report
# when he's tapped, a line about one session, the lamp, the phone, and the odd things his radio comes out with.
import random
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
NEEDS = ["Phone's for you boss. It's Claude, about {project}.",
         "Boss, Claude's on the line. Something about {project}.", "Claude needs a word chief. {project}.",
         "Line one's for you Mister K. Claude, about {project}.", "Claude's asking for you pal. It's {project}.",
         "Pick up ace. Claude's stuck on {project}.", "Claude could use you partner. {project}.",
         "You're wanted friend. Claude, about {project}.",
         "Dame on line two boss. Name of Claude. It's about {project}.",
         "Claude's holding on line one chief. {project}.", "Somebody's knocking sir. It's Claude, about {project}.",
         "Claude's waiting on your word Mister K. {project}.",
         "Phone's ringing off the hook pal. Claude, on {project}.",
         "Got a call from Claude ace. Needs you on {project}.",
         "Claude's hit a wall on {project} partner. Needs your say.",
         "Claude's got a question friend. It's about {project}.",
         "Better pick up boss. Claude's calling about {project}.",
         "Claude won't talk to anybody but you chief. {project}.", "Message from Claude sir. {project} needs you.",
         "Claude's sitting tight on {project} Mister K. Waiting on you.",
         "Line two pal. Claude, and it's about {project}.",
         "Claude's got a lead on {project} ace. Needs your go-ahead.",
         "Your desk partner. Claude's on {project} and needs a hand.",
         "Claude's calling from {project} friend. Says it can't move without you.",
         "Telegram boss. Claude. Stop. {project}. Stop. Needs you. Stop.", "Ring ring chief. Claude, about {project}.",
         "Claude's asking for the boss sir. That's you. {project}.",
         "The kid from {project} is on the phone Mister K. It's Claude. Wants you."]
DONE = ["{project}'s done sir.", "Case closed chief. {project} is finished.", "Claude wrapped up {project} boss.",
        "{project}'s all yours Mister K.", "That's a wrap on {project} pal.", "Claude cracked {project} ace.",
        "{project}'s in the bag partner.", "Good news friend. {project} is finished.", "{project}'s wrapped up boss.",
        "Claude closed the file on {project} chief.", "{project} is solved sir.",
        "Another one for the cabinet Mister K. {project}'s done.", "Claude put {project} to bed pal.",
        "{project}'s off the books ace.", "Claude nailed {project} partner.",
        "File it away friend. {project} is finished.", "Claude's done with {project} boss. Your move.",
        "{project}'s signed sealed and delivered chief.", "The case on {project} is closed sir.",
        "Claude got to the bottom of {project} Mister K.", "{project} is put away pal. Clean job.",
        "That's {project} done ace. Claude's putting its feet up.", "Claude cleaned up {project} partner.",
        "{project}'s ready for you friend.", "Word just came in boss. {project} is finished.",
        "Claude's back from {project} chief. Job's done.", "Another case down sir. {project}.",
        "{project}'s finished Mister K. Not a loose end in sight."]
WORKING = ["Claude's on {project} chief.", "Still working {project} boss.", "Claude's hard at {project} Mister K.",
           "Still on {project} pal.", "Claude's digging into {project} partner.",
           "Claude's still on {project} boss. No coffee break.", "{project}'s still open chief.",
           "Claude's working {project} sir. Still digging.", "Claude's not letting go of {project} Mister K.",
           "Claude's got its nose in {project} pal.", "Still at {project} ace.",
           "{project}'s keeping Claude busy partner.", "Claude's knee deep in {project} friend."]
FINISHED = ["{project}'s done sir.", "{project}'s closed chief.", "{project}'s wrapped ace.",
            "{project}'s finished friend.", "Claude finished {project} boss.",
            "{project} went in the cabinet Mister K.", "Wrapped {project} pal.", "{project}'s all done partner.",
            "Claude put {project} away chief."]
QUIET = ["Nothing running boss. Claude's gone home.", "Quiet night chief. Not a case on the desk.",
         "Not a thing Mister K. Claude's off the clock.", "All quiet pal. Even the phone's bored.",
         "Slow night partner. Nothing doing.", "Desk's empty boss. Just me and the rain.", "Nothing on the wire chief.",
         "Claude's not on any case sir. Quiet as a church.", "No calls Mister K. Not even a wrong number.",
         "Slow night ace. I'm counting raindrops."]
QUIET_AFTER = ["All quiet sir. {project} was the last to close.", "Nothing open boss. Last one out was {project}.",
               "Nothing doing ace. {project} wrapped up last.", "All clear friend. {project} was the last case.",
               "Quiet now boss. {project} was the last one.", "Nothing open chief. {project} closed last.",
               "Empty desk pal. {project} was the last to go.", "All done Mister K. The last case was {project}."]
LAMP = ["I do my best thinking in the dark boss.", "Saves on the electric bill chief.", "Easy on the eyes sir.",
        "Never liked the spotlight Mister K.", "Sets the mood partner."]
NOBODY = ["Nobody on the line boss.", "Just the dial tone chief.", "Wrong number pal.", "Line's dead ace.",
          "They hung up friend."]
radio_left = []  # The radio lines not heard yet in this round (each is said once before any comes again)
lines_left = {}  # Each kind of line (by its list): the lines not said yet in this round

# One of a few ways to say something, with its blanks filled in: shuffled, so each line is said once before any comes
# again
def one_of(lines, **blanks):
    left = lines_left.setdefault(id(lines), [])

    # A new round starts once every line has been said
    if not left:
        left.extend(random.sample(lines, len(lines)))
    return left.pop().format(**blanks)

# The radio's next line: a random one, never the same twice until all have been heard
def radio_line(clock):
    # A new round starts once every line has been heard
    if not radio_left:
        radio_left.extend(random.sample(RADIO, len(RADIO)))
    return radio_left.pop().format(time=clock)

# Claude's news as it happens: it needs you in a project, or it finished one
def news_line(state, project):
    # Needing you, or done
    if state == "needs":
        return one_of(NEEDS, project=project)
    return one_of(DONE, project=project)

# A line about one session: what Claude is on, that it waits for you, or that it finished
def session_line(state, project):
    # Each state has its own lines
    if state == "working":
        return one_of(WORKING, project=project)
    elif state == "needs":
        return one_of(NEEDS, project=project)
    return one_of(FINISHED, project=project)

# John's report when nothing runs: the last project that closed today, or a dry line
def quiet_line(project=""):
    return one_of(QUIET_AFTER, project=project) if project else one_of(QUIET)

# What Claude asks, read out when the phone is picked up
def question_line(project, question):
    return f"Claude, on {project}. {question}" if question else f"Claude needs you at the PC boss. {project}."

# The lamp going off
def lamp_line():
    return one_of(LAMP)

# The phone with nobody on it
def nobody_line():
    return one_of(NOBODY)

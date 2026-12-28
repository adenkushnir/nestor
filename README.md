# Nestor

Nestor makes a Google Nest Audio speaker do things Google Home can't do on its own. It runs as a Python app on a Windows
PC on the same Wi-Fi.

## Planned features

- **Speak anything** from a terminal (`python speak.py "dinner's ready"`) or from any program through a local web API.
- **Alerts** from your computer: Claude Code finished a task, a GitHub Actions run failed, a long command is done.
- **Reminders and a morning briefing** with weather, news, sunrise and sunset, and your Google Calendar.
- **"Hey Google" commands that run Nestor's code**, using Google Home routines: "start my day" ends the sleeping
  period and gives the day ahead, "goodnight" previews tomorrow, plus "what's next" and "next train".
- **Phone control panel** on your home Wi-Fi.
- **"Hey John" voice assistant**: a microphone by the wall screen hears you, Claude answers out loud on the speaker,
  and it can set reminders, add plans to Datebook, search the web and control Nestor.
- **Govee lights**: alert flashes, focus colours, goodnight fade.
- **Spotify**: John plays and controls the music on your phone or laptop, and Nestor keeps track of what's playing for
  the wall screen.
- **Datebook** (the [Datebook](https://github.com/adenkushnir/text-to-calendar) phone app): its leave-by alerts,
  travel changes and reminders spoken at home, and its plans, lists and reminders in the briefing.
- **The Tinker Board:** Nestor can run 24/7 on an ASUS Tinker Board with a 7" screen and a USB microphone (see
  [board/README.md](board/README.md)).
- **The wall display** on that screen: your day in Datebook's look, over a rooftop garden that follows the time of
  day and the weather, with a hare in a grey suit (John's face) walking it.

## How it works

Nestor talks to the speaker over the Cast protocol on your local network (no Google account or cloud needed). It turns
text into speech with Microsoft Edge neural voices and serves the audio from the PC so the speaker can play it.
Everything it says can come through as a 1920s radio announcer (a little brisker and brighter, through a thin, gritty
old wireless set with soft static); Claude Desktop switches it on and off. While it's on, every line (answers and
his short "Yes boss?" clips too) waits for its radio version; only if that fails does the line go out in his normal
voice, so he's never silent.

## Setup (Windows, Git Bash)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m nestor --list-speakers
```

Copy `config.example.yaml` to `config.yaml` and set `speaker_name` to your speaker's name from the list. The first time
Nestor runs, Windows asks whether Python may use the network: allow it on **private** networks, because the speaker
fetches its audio from the PC.

## Use

Run the service, which keeps the speaker connection open so messages play quickly:

```bash
.venv/Scripts/python -m nestor
```

Make the speaker talk from any terminal:

```bash
.venv/Scripts/python speak.py "Dinner's ready"
```

If the service isn't running, `speak.py` connects to the speaker itself (a few seconds slower).

From any program on the PC or your home network:

```bash
curl -X POST http://localhost:8765/speak -H "Content-Type: application/json" -d '{"text": "Backup finished"}'
```

Add `"wait": true` to get the reply only after the message has been spoken. Note that anyone on your home Wi-Fi can
reach this API.

Nestor plays a chime and speaks at the speaker's own volume (it never changes the volume for announcements, since
every change makes the speaker's sound; only alarms turn it up). Audio that was playing in the speaker's
built-in media player resumes. Music from apps like Spotify on the speaker itself stops and has to be restarted by
hand; Spotify on your phone or laptop is just turned down while Nestor speaks (see [Spotify](#spotify)).

## Alerts

Alerts are announcements from your computer. Unlike `speak.py`, they respect **quiet hours** (`quiet_hours` in
`config.yaml`, 22:00–08:00 by default). Alerts that arrive at night are saved and played when quiet hours end, starting
with "While you were asleep, 3 messages came in."

Any program can send one:

```bash
curl -X POST http://localhost:8765/alert -H "Content-Type: application/json" -d '{"text": "Backup finished"}'
```

### Long commands: tell.py

`tell.py` runs a command, then says whether it worked and how long it took ("Train finished after 12 minutes", or
"Build failed after 40 seconds, with exit code 1"):

```bash
.venv/Scripts/python tell.py python train.py --epochs 50
.venv/Scripts/python tell.py --name "The export" ./export.sh
```

To use it from any folder as just `tell`, add this line to `~/.bashrc` (Git Bash):

```bash
alias tell='"/c/Vibes/Datebook/Google Home/.venv/Scripts/python" "/c/Vibes/Datebook/Google Home/tell.py"'
```

### Claude Code

`hooks/claude_code.py` tells [John's office](#the-wall-display) on the wall what each Claude Code session is doing: a
tab shows it working and John types, his phone rings when Claude asks you a question or waits for you to allow
something, and when a reply that took longer than `claude_min_minutes` (1 by default) is done John says so on the
speaker ("Claude wrapped up Red Piste boss."). Shorter replies finish without a word. Once Claude has
worked for a minute, or as soon as it needs you, the office opens on the wall by itself, and it goes back to the wall a
minute after every session is done (an office you opened or closed yourself is left alone). Add the hook to
`~/.claude/settings.json`:

```json
{
  "hooks": {
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\"", "async": true}]}],
    "PreToolUse": [{"matcher": "AskUserQuestion", "hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\"", "async": true}]}],
    "PostToolUse": [{"hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\"", "async": true}]}],
    "Notification": [{"hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\"", "async": true}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\"", "async": true}]}],
    "SessionEnd": [{"hooks": [{"type": "command", "command": "\"C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe\" \"C:/Vibes/Datebook/Google Home/hooks/claude_code.py\""}]}]
  }
}
```

The hook runs in the background (about a third of a second of Python after each tool Claude uses). A reply you stop
by hand sends no event, so its tab leaves about a minute later; and after you allow a command, the phone keeps ringing
until that command has finished. The hook prints nothing and always succeeds, so it never gets in Claude Code's way,
even when Nestor isn't running.

### GitHub

While `python -m nestor` runs, it checks your GitHub repos every 5 minutes and announces:

- a CI check that fails ("The Android check failed on Datebook"), and when it passes again;
- new stars;
- new issues and pull requests opened by other people (not you, and not bots).

It uses the GitHub CLI's login (`gh auth login`), so Nestor stores no token. The first check after setup only records
what is already there. Turn it off with `github_watch: false`.

`spoken_names` in `config.yaml` sets how folder, repo and branch names are said, e.g. `"red-piste": "Red Piste"`.

## Reminders

Each reminder is spoken twice: a heads-up 15 minutes before ("In 15 minutes: call mum.") and again at its time
("Reminder: call mum."). Reminders are alerts, so during quiet hours they are held until morning; `remind` warns you
when that will happen. Nestor must be running at the time for a reminder to be spoken.

One-off reminders, with the time at the start or the end:

```bash
.venv/Scripts/python remind.py 18:00 call mum
.venv/Scripts/python remind.py tomorrow 9:30 dentist
.venv/Scripts/python remind.py take the pizza out in 20m
.venv/Scripts/python remind.py fri 7pm dinner with Sam
.venv/Scripts/python remind.py 12/3 2pm haircut
```

Repeating reminders go in `reminders.yaml` (copy `reminders.example.yaml`). Nestor rereads it on every check, so edits
work without a restart:

```yaml
- text: Fencing training
  days: [tue, thu]     # or daily, weekdays, weekends, sun
  time: "18:00"
```

## Briefing

```bash
.venv/Scripts/python briefing.py          # speak it now
.venv/Scripts/python briefing.py --show   # just print it
.venv/Scripts/python briefing.py --json   # the data behind it
.venv/Scripts/python briefing.py --tomorrow   # tomorrow's preview instead (works with --show and --json)
```

The briefing gives:
- the date, the weather (Open-Meteo, free, no key), and sunrise and sunset;
- what's still on your calendar today (the first 5, from Datebook) and when to leave for the next thing;
- today's reminders (Nestor's and Datebook's), and bills and assignments due, grouped by class ("for Movie VFX, Unit
  11 Discussion Forum and Unit 11 Homework"). Canvas course codes are never read out; set short class names in
  `class_names` in `config.yaml`;
- the plans waiting in Datebook;
- GitHub news from overnight.

The tomorrow preview gives tomorrow's weather, how many things are on your calendar, the first one and when to
leave for it, what to bring, reminders, what's due and the waiting plans. Set `home_location` in `config.yaml` to
`"Town, ST"`, a ZIP code or `"lat,lon"` for the weather.

To use `remind` and `briefing` from any folder, add these to `~/.bashrc`:

```bash
alias remind='"/c/Vibes/Datebook/Google Home/.venv/Scripts/python" "/c/Vibes/Datebook/Google Home/remind.py"'
alias briefing='"/c/Vibes/Datebook/Google Home/.venv/Scripts/python" "/c/Vibes/Datebook/Google Home/briefing.py"'
```

## Hey John

John is Nestor's voice assistant. Call him in any of these ways, and he answers out loud on the speaker:
- **"Hey John"**, wait for his word ("Yes boss?"), then ask. Anything said in the same breath as his name is left out:
  he says his word and listens;
- **"Goodnight John"** or **"Good morning John"**, in one breath.

"Good morning / start my day" and "goodnight" run straight away without asking Claude. Things he can do:


- "What's on my calendar tomorrow?" or "Did my package come?" (from Datebook)
- "Add dinner with Sam Friday at 7 to Datebook" (your phone shows Datebook's prompt to confirm)
- "Remind me in 20 minutes to take the pizza out"
- "Start my day" ends the sleeping period, reads the day ahead, then anything held overnight
- "Goodnight" previews tomorrow and starts the sleeping period until quiet hours end
- "Turn the volume down to 30", "What were the last alerts?", "Remember my locker code is 4412"
- "Set a timer for 10 minutes", "Wake me up at 7", "Set an alarm for 6:45 every weekday"
- "Where is my phone?" rings it, even on silent (see [Finding your phone](#finding-your-phone))
- "When's the next train?" or "Next train back from New York?" (live NJ Transit)
- "When's the next LX from College Ave?" (live Rutgers campus buses)
- Anything else, with web search: "Who won the game last night?"

John is warm and a little film-noir, keeps his answers to a sentence or two, only answers what you asked, and now
and then calls you sir, boss, chief, pal, ace, partner, friend or Mister K. After an answer, he listens for about 5
seconds for a follow-up without "Hey John". Say "stop" or "never mind" to end: a short phrase with "never mind" or
"forget it" in it ("oh never mind", "never mind John") ends things in silence, with no tone. On the board, saying
"never mind" or "forget it" over him while he answers cuts him off. You'll hear:
- a short word in his own voice when he's listening ("Yes boss?", "Go on.", a different one each time);
- a falling tone when he's got it;
- "Didn't catch that boss." (or similar) if he heard too little, like a stray "the"; then he listens again;
- a short line while a longer answer is on its way ("One sec chief.", "Let me look into that.");
- one soft note after an answer: he's still listening for a follow-up, and the wall's glow and the light strip dim as
  that time runs out;
- a low tone if something went wrong.

**Stopping him with a tap:** while John talks, a tap anywhere on the wall stops him: in a conversation it ends it, and
anything he's saying on his own (an alert, Claude's news, the good-morning briefing) is cut off and dropped, with
whatever was waiting to be said. On the dark night screen one tap stops him and wakes the wall. A ringing alarm keeps
its own Stop and Snooze buttons.

**Muting the microphone:** tap **Mic** beside **Cards** on the wall and it turns red, **Mic off**: John can't be
woken by "Hey John" at all until you tap it again (a "stop" to a ringing alarm still works). Muting during a
conversation ends it. It stays as set through restarts, and Claude (the `mute_john` tool) and the phone
(`POST /john/mute` with `{"muted": true}` or `false`) can switch it too.

For music, see [Spotify](#spotify); for lights, see [Govee lights](#govee-lights).

### Finding your phone

"Hey John, where is my phone?" makes the phone ring for up to 2 minutes at full alarm volume, even on silent, and
vibrate. Pressing a volume button on it stops it. It needs the Datebook app, paired with Nestor.

On Nestor's own Wi-Fi that works by itself. To ring the phone anywhere it has internet, set up Google's push service
(Firebase, free) once:
1. In the [Firebase console](https://console.firebase.google.com), create a project (Google Analytics isn't needed).
2. Add an Android app with the package name `io.github.adenkushnir.datebook`, download `google-services.json`, put it in
   Datebook's `android/app` folder, and build and install Datebook again.
3. In **Project settings > Service accounts**, choose **Generate new private key** and save the file as
   `data/firebase_key.json` in Nestor's folder. It's a secret: never commit or share it.
4. Open Datebook once on Nestor's Wi-Fi, so it can tell Nestor how to reach the phone.

Only the word "ring" and a random number go through Google.

### John's rules

Your own rules for how John talks and answers, on top of his built-in style (where they differ, yours win). Set them
from a Claude Desktop or Claude Code chat with the [Nestor connector](#claude-code-and-claude-desktop):
- "Show me John's rules": the chat opens an artifact called **John's rules**, a page of every rule by category, with
  its number, when it applies and whether it's on. The chat updates that page after every change.
- "Add a rule for John: never call me chief", "Keep answers to one sentence after 10 PM on weekdays", "No sports talk
  during quiet hours".
- "Turn off rule 3", "Make rule 2 weekends only", "Make rule 4 apply all the time", "Delete rule 5".

Each rule has a category (Personality, How he answers, Words and names, Topics, Never do) and, if you like, times:
clock times (past midnight works, like 22:00 to 07:00), days, and one of Nestor's own times (quiet hours, awake hours,
phone away, phone home). A rule with no times always applies. Before a new or changed rule is saved, Claude checks it
against the others; if it clashes, the chat tells you which ones and asks whether to replace them, keep both, or drop
the new one. Rules are kept in `data/john_rules.json`, and John picks up changes on his next answer.

### Timers and alarms

Timers and alarms ring on the speaker in bursts of the alarm tone with a few seconds' gap, so John can hear you. The
first burst also says what's ringing ("Your pasta timer is done.", "It's 7 AM. Gym."). While it's ringing:
- **"Stop":** stops it. There's no need for "Hey John" first while something rings, but "Hey John, stop" works too.
- **"Snooze":** rings again in 9 minutes, or as long as you say ("snooze for 2 minutes").

They ring at `alarm_volume` (75% unless set in `config.yaml`). Alarms ring up to 5 minutes and timers up to 1
minute if nobody stops them. They ring even in the sleeping period.
Stopping an alarm during the sleeping period also runs "start my day". Alarms can repeat ("every weekday", "Monday,
Wednesday and Friday"). Ask John to list or cancel them. They're kept in `data/timers.json`.

### Study sessions

"Start a study session", "study timer" or "study with me, 45 and 15, until 9": John needs a focus length, a break
length, a start ("now" works) and an end, and asks only for what you didn't say, one short question at a time. "The
usual" is your last session's lengths (45 and 15 before the first). An end that lands in a break moves back to the
close of the last focus block, and one inside a focus block cuts it short; John says so, then reads it back in one
line: "45 on, 15 off, 3 to 8:45. You're on."

At each switch the speaker rings like an alarm (up to 5 minutes, even in the sleeping period; "stop" stops it, and
stopping late doesn't move the next switch) and says what's next: "Break time, 15 minutes.", "Back to it, 45
minutes.", "That's the session, done." A later start rings too ("Time to focus, 45 minutes."). Also: "how long is
left", "change the end to 8", "end the session", and "pull up the study timer" (the wall card). Starting a new one
while a session is on asks first. Ending or changing a session never touches your other timers and alarms.

One session is kept in `data/study_session.json`, and the block now is worked out from the clock, so it carries on
after a restart and past midnight. The wall shows a full-screen Study timer card for the whole session ("Focus /
until five.", "Take a break / until 5:15.", "Starting / at three.", then "That's it / for now." for 10 minutes), light
before sunset and dark after, with a thin bar along the bottom for the block now. Close keeps it closed until you ask
for it.

### Trains

"When's the next train?" reads NJ Transit's live departure board for your trip: the next 3 trains, their tracks and
delays. Ask "the next train back" for the other way, or name any two stations. It uses your NJ Transit developer
account (the same one as Datebook) and keeps its sign-in token in `data/`, because NJ Transit allows only 5 new
tokens a day. Your trip is Datebook's saved trip once Datebook is linked; until then, set `train_from` and
`train_to` in `config.yaml` to the stations' two-letter codes, e.g. `"NB"` and `"NY"`.

### Rutgers buses

"When's the next LX from College Ave?" gives the next two buses from that stop with their live delays ("The LX leaves
College Ave at 2:16, two minutes late, then another at 2:22"). Name any stop in your own words, and a route or where
you're going if you like. Trips John plans by transit ("show me the journey to Tillett Hall") swap a walk for a campus
bus when the bus lets you leave later or get there sooner, with stops up to a 15-minute walk away; "by bus" always takes
one. The timetable comes from Rutgers' own TripShot feed (no account), downloaded into `data/rutgers-buses/` and
fetched again weekly; live times come from the same feed.

**How it works:**
- **Hearing his name:** whenever a speech detector ([Silero](https://github.com/snakers4/silero-vad), via
  [openWakeWord](https://github.com/dscripka/openWakeWord)) hears a short phrase, a tiny Whisper model checks whether
  it starts with "Hey John" or ends in ", John". There's no training. Talking *about* someone named John ("I'll call
  John") doesn't wake him, because speech-to-text only writes the comma when you're talking *to* John. On the board
  (Vosk), word-spotting hears instead: Vosk is fed the microphone live and only picks between "Hey John", the
  morning and night greetings, and anything else, so he's called about 0.3 s after you stop (writing down each whole
  phrase took the board 3-8 s). A trained openWakeWord model (`hey_john.onnx` in the project folder) is used instead
  if you have one.
- **Speech to text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) turns what you say into text, on
  the PC. With `speech_to_text: openai`, what you say after "Hey John" goes to OpenAI live, while you talk, so the
  words are ready about half a second after you stop; if OpenAI can't be reached, Whisper hears it instead.
- **The answer:** Claude (Opus 5.5 at low effort) answers, using Nestor's tools.

**Privacy:** with Whisper, your voice never leaves the PC (with `openai`, what you say after "Hey John" goes to
OpenAI). Only the text of what you said goes to Claude, along with what Nestor
looks up for the answer.

### Setting up John

1. **A Claude API key just for Nestor:** in the [Anthropic Console](https://platform.claude.com), create a new API key
   (name it "Nestor") and set a monthly spend limit if you like.
2. Create a file called `.env` in the project folder (git never sees it) with the key:

   ```
   ANTHROPIC_API_KEY=sk-ant-...
   NJT_USERNAME=your NJ Transit developer username (for trains)
   NJT_PASSWORD=its password
   OPENAI_API_KEY=sk-... (optional: only for speech_to_text "openai", John's live hearing)
   GOOGLE_MAPS_KEY=... (optional: for John's journeys; a Google Cloud key with Routes API and Places API (New))
   ```

3. Nothing to train: John listens for the words. (If you ever train an openWakeWord model for "Hey John", save it
   in the project folder as `hey_john.onnx` and it's used instead.)

4. In `config.yaml`, set `john_owner_name` to your name. Once a USB microphone is plugged in, set `microphone` to part
   of its name; `python -m nestor` logs which microphone John is using.
5. Start Nestor (`python -m nestor`). The first start downloads the speech-to-text model (about 500 MB). It logs
   `Hey John is listening on ...`, or lists what's still missing.

John's settings in `config.yaml`:

| Setting | What it does |
|---|---|
| `john_speech_threshold` | How sure the speech detector must be that it hears a voice; `python -m nestor --mic-test` shows its scores |
| `john_wake_whisper` | The small model that checks phrases for "Hey John" (`tiny.en`, downloaded the first time) |
| `john_wake_threshold` | Only with a trained `hey_john.onnx`: lower wakes more easily, but also by mistake |
| `whisper_model` | `small.en` (more accurate) or `base.en` (faster) |
| `john_model`, `john_effort` | The Claude model and effort |
| `john_follow_up_seconds` | How long he listens for a follow-up |

John's memory is in `data/memory.json`. The sleeping period that "goodnight" and "start my day" change is in
`data/sleep.json`.

## Govee lights

Nestor controls Govee lights over the home Wi-Fi with Govee's LAN API. It's local and instant, with no Govee
account. In the Govee Home app, open each light, then its settings, and switch on **LAN Control**. Nestor finds the
lights by itself when it starts. Turn them off for Nestor with `govee: false` in `config.yaml`.

**What the lights do by themselves:**
- **Alerts:** a white flash when an alert is spoken. A Datebook leave-by gets an amber pulse, and "leave now" gets
  red flashes. Afterwards the lights go back to exactly what they were showing, mood included.
- **John:** they glow Datebook's aqua while John listens and thinks, from the moment you start talking (a "Hey John"
  with nothing said after it leaves the lights alone).
- Alerts and John's glow use the `signal_lights` group (every light if it's empty), e.g. just the wall.
- **Good morning:** a 2-minute sunrise on every light, from dim candle orange to bright daylight, while the day
  ahead is read. Only from 4 AM until noon; at other times he reads the day and the lights stay as they are.
- **Goodnight:** every light that's on fades out over a minute.

**Groups:** name groups of lights in `config.yaml` by their device ids (Nestor logs them when it finds the lights):

```yaml
light_groups:
  "wall": ["2F:3A:..."]
  "living room": ["04:DC:...", "04:5B:..."]
```

"The wall" or "the living room lights" then means just that group. Plain "lights" means the `plain_lights` group
(all of them if it's empty), and "both lights" or "all the lights" always means every light. Each group can play
its own mood at the same time, and setting one group takes only that group out of its mood.

**Strip animations:** a mood can also carry an animation that moves along a light strip's segments (a band sweeping
round the wall, a sliding gradient, your own frames), streamed to the strip 20 times a second over the Wi-Fi. Bulbs
play the mood's usual effect. The format, with examples, is in [docs/animations.md](docs/animations.md).

**Changes from other apps win:** before Nestor changes a light (each frame of a moving mood, or each step of the
sunrise and goodnight fades), it first checks the light still shows what Nestor sent last; steady moods are checked
every 1.5 seconds. If a light shows something else (you changed it in the Google Home or Govee app), Nestor leaves it
alone and looks again; still different, and its group leaves the mood or fade within about a second and keeps what you
set. The other group carries on. John's glow and alert flashes last only a few seconds and don't check (a strip still
reports its old look for up to 0.6 s after a change, which looked like an app had changed it): afterwards the lights
always go back to what they showed before. (A scene playing from the Govee app comes back as a still colour after the
glow or a flash: Govee's LAN control can't restart scenes.)

**By voice:**
- "Lights to blue, John", "the wall at 30 percent", "living room lights off", "focus mode".
- **Moods, as a conversation:** only when you ask for lighting. Just saying what you're doing doesn't start one.
  1. "Hey John, I want lights for a movie I'm watching."
  2. He asks a question or two: what kind, cozy or lively. "A comedy, cozy."
  3. He shows one look at a time on the lights, each with a name he makes up ("This is Popcorn Sunset: warm amber,
     slowly breathing"), and asks what you think. He waits a little longer for your answer after showing a look.
  4. Say "next", "go back", "that one", or tweak it: "warmer", "slower", "more purple", "dimmer".
  5. He remembers what you liked for next time and offers to save it, e.g. "save it as comedy night".
  6. Later: "Comedy night, John", "What moods have I saved?", "Delete the horror one".
- **Moods that ask for colours:** "Make Movie Time ask for colours" keeps its effect, speed and brightness, but asks
  which colours (1 to 4) every time you use it, and starts once you answer. "Stop asking for colours" turns it off.

**Effects** are made by Nestor, by changing the colours a few times a second:
- steady;
- breathe (slowly brightening and dimming);
- drift (blending between colours);
- flicker (like a candle);
- lightning (dim, with white flashes);
- party (hopping between colours).

Each comes slow, medium or fast. Saved moods are in `data/moods.json`.

**In Datebook:** the Lists tab's Moods list plays, renames and deletes saved moods, ticks the two the Lights widget
shows, and opens a mood designer whose changes show live on the lights. The designer's Chat asks a few tap-to-pick
questions, then shows looks, using Nestor's own Claude key (`POST /moods/chat`). Whenever a mood is saved, renamed,
changed or deleted, or the lights change, Nestor pings the phone (a `refresh` action) so the list and widget keep up.

## Spotify

John controls Spotify on your phone or laptop; the music doesn't play on the Google speaker. Nestor also keeps track
of what's playing, for the wall screen.

**By voice:**
- "Play Taylor Swift, John", "play my Gym playlist", "play the album 1989", "play Levitating".
- "Pause", "resume", "skip", "go back", "what's playing?".
- "Play it on my laptop" moves the music there.

When nothing is playing, John starts the music on the device you last used, if Spotify is open on it. While John
listens or Nestor speaks, the music is turned down to `music_duck_volume` (20% unless set in `config.yaml`) and back
up afterwards. Devices that don't let other apps change their volume are paused instead. While music plays, John
doesn't listen for a follow-up after answering (the microphone would hear the music), so say "Hey John" again.

John keeps it short: "Playing Taylor Swift.", "Paused your music.", "Skipped." He only names the song when you ask
what's playing ("Levitating by Dua Lipa"), and never says the device.

**Setup (once):**
1. Spotify only lets Premium accounts use its developer API.
2. Open the [Spotify developer dashboard](https://developer.spotify.com/dashboard), sign in and click **Create app**:
   - name and description: anything, e.g. "Nestor";
   - Redirect URI: `http://127.0.0.1:8765/spotify/callback` (Spotify doesn't allow `localhost`);
   - API: **Web API**.
3. Open the app's settings, copy the **Client ID**, and add it to `.env` as `SPOTIFY_CLIENT_ID=...`. No client secret
   is needed: Nestor signs in with PKCE.
4. Restart Nestor, then open `http://127.0.0.1:8765/spotify/login` in a browser on the same PC and allow access.

The sign-in is kept in `data/spotify_token.json` and the last device used in `data/spotify_device.json`. Turn Spotify
off with `spotify: false` in `config.yaml`.

## The wall display

The Tinker Board's 7-inch screen shows Nestor's page at `/screen`, full-screen in a kiosk. When Nestor has been
restarted (after an update, say) the page loads itself again, so it's never left showing an older version. It has:

- **The scene:** a glossy 3D rooftop garden in six lights (night, blue hour, morning, midday, golden hour, sunset),
  worked out from today's sunrise and sunset exactly as Datebook does, and a picture for every weather. Late at night
  it dims by up to 30%. Rain, snow and fog fall in the open gap left of the cards; the pool shimmers, stars twinkle on
  clear nights, there's a lens flare at golden hour and a glass bubble now and then.
- **The hare** (John's face): walks between the big tree, the pool's rim and the pergola every 20-40 seconds on dry
  days, dressed for the weather (sunglasses, umbrella, overcoat, trench coat), and dozes at night.
- **The clock and weather:** the time, the date, the temperature and words, and "Rain from 4 PM" when rain is coming.
- **The Next card:** the next event today with its start time, countdown, place, when to leave and what to bring, and
  its train's live status; orange when it's time to go; "Nothing else today" when nothing's left.
- **The rail:** Later today (with your list counts, or "Updated 3 h ago" when the phone's been away a while), the
  trains for your saved trip (the one that just left, then the next three), men's foil this week (LIVE while one is on)
  and what's playing on Spotify.

- **Timers and alarms:** each running timer is a chip under the clock with a ring that fills up. When one rings, an
  orange card takes the Next card's place with Stop and Snooze 9 min, and the hare taps his watch.
- **The night clock:** in the sleeping period the wall goes black with the time and your first alarm in dim amber. A
  touch shows the full wall for 30 seconds.
- **John:** while you talk to him, all four edges glow and the hare's eyes match: aqua while he listens, talks and waits
  for a follow-up, amber while he thinks.
- **Bigger screens:** your week, the weather in words for the next 12 hours, men's foil this week, your trip to the
  next plan, your lists (to do, bills, assignments, trips, packages), the trains both ways and what's playing. Tap Later today
  (then "Lists ›" to flip to your lists), the weather line, the Next card, the Trains, music or men's foil card, or
  ask John ("show me my week on the wall"); they close after 30 seconds. The trip opens by itself at leave time.
- **Journeys:** ask John "show me the journey to Menlo Park Mall by bus", "how would I get to Hoboken by 7?" or "drive
  to New Brunswick station, then the train to Newark Airport": the wall shows every step (walks, each train or bus with
  its stops and times, transfers) and John says it in a line. Ask follow-ups ("what if I leave at 3?"), and "make it a
  plan" puts it straight on your calendar through Datebook. Needs `GOOGLE_MAPS_KEY` in `.env`; journeys start from
  `home_address` in config.yaml (else `home_location`).
- **John works the wall:** anything a tap can do, John can do by voice, and more: "flip the trains" (the Trains screen
  to the way back, until you flip it again), "show the trains from New York", "show next week", "open my bills",
  "show the stops for the 4:40", "scroll down", "close that", "turn the wall off for an hour" (a tap wakes it for 30
  seconds), "dim the wall", "keep the wall on tonight", "hide men's foil for today", and "undo that" for his last
  change. He knows what's on the wall, what he changed glows aqua for a moment, and he opens a screen by himself
  when it helps an answer. Tap ⇄ in the Trains screen's title to flip it, or in the rail card's title to open it
  flipped.
- **John's office:** tap the hare, or ask John ("show me your office"), and the wall becomes his noir office on a
  rainy night: John at his desk in his trench coat, with a slim strip on top for the time, the weather, running timers
  and your next plan. It shows what Claude Code is doing on the PC: a tab along the bottom for each session (working,
  needs you, done), John typing while Claude works, and his phone ringing with his eyes flaring when Claude asks you
  something; tap the phone or that tab and he picks up and reads the question out while a paper shows it (you answer
  on the PC). John says Claude's news out loud as it happens ("Phone's for you boss", "Nestor's done sir") and answers
  taps the same way, with nothing written on the screen: tap him for a status report, a tab for a line about that
  session, the lamp to switch it off, and the radio for a random line from his station. Tap the record player to pause
  Spotify or carry on where it left off: a record spins over it with the album's cover as its label and the strip
  names the song while music plays. The filing cabinet shows what Claude finished today, and the door leaves. Rain
  runs down the window, a passing car's lights sweep the wall now and then, the lamp flickers and the ceiling fan
  turns. John moves in every pose but the dark one, where he sits still until he speaks (at his desk he sighs and
  glances aside about once a minute; he types, turns a page, watches the rain, dozes) and talks in every pose when he
  speaks, his mouth closing in the pauses between his phrases (patches cut from short video clips, laid over the still
  pictures; Nestor notes when each word is spoken as it makes the speech). Cards you ask John for while the office is
  open show over it, where the wall would put them. The office steps aside for anything that rings and for a bigger
  screen, and the night clock takes over at bedtime. The garden scene rests while it's open, and the lite look swaps
  the pictures without fading and keeps the room still. Sessions come in through `POST /office/session` from the
  [Claude Code hook](#claude-code) on the PC, which also opens the office by itself; `/screen/office-test.html` has
  buttons that pretend to be Claude Code.
- **John's gaming loft:** tap the little laptop by the big tree (a JSON logo bounces on its screen), or ask John ("open
  the gaming screen"), and the wall becomes his loft in the glass city, with John gaming in his chair. It's in the
  light of the day and the weather, with flyers crossing the sky and rain, snow, fog or storm flashes outside the
  glass. His monitors play your clips, the same one on all three and another every 12 seconds, and the left one shows
  the album cover while music plays. The desk and ceiling strips show what the wall's Govee strip shows; the loft
  only reads it (`GET /lights/strip`) and never changes a light. A glassy strip on top has the time, Home, the song,
  "Claude needs you" (a tap opens the office) and the next plan with how many more today. Alarms and timers ring over
  the dimmed loft, cards you ask for show on top, and the office doesn't open by itself. Home, "I'm done gaming", the
  night clock and turning the wall off all close it. The clips (GIF or animated WebP) go in `data/gaming-clips/`,
  which is never committed; `board/send-gaming-clips.sh aden@<board address>` sends them to the board.
- **Crossing things off:** "cross off the phone bill", "I handed in the lab report", "add milk to my to-do list",
  "remind me to return the book Friday" (a to-do with a day). It happens at once: crossed-off things stay struck
  through and faded for the rest of the day, then go, and Datebook on the phone catches up whenever it's next home.
  The Lists screen has a To do column first (to-dos and today's reminders); tap anything there to cross it off or
  bring it back.
- **Cards:** 13 fixed card types, each one card with a plain name: Timer, Study timer, Alarm, Buses, Trains, Trip,
  Weather, Clock, Countdown, Scores, List, Package and Custom. The "Cards" button under the clock opens a tile for
  each. Ask John ("show me the buses", "set a timer") or tap a tile, and only what's missing is asked, one short
  question at a time: John says it, and the wall shows the blank card (dashed slots where the answers go), the
  question, the type's quick picks in blue and real choices in grey (stops near home and recent ones, the routes that
  call there, Datebook's lists...), and Cancel. A tap and a spoken answer do the same; whichever comes first wins,
  and a tap cuts John off. Silence gets the question once more, then the card closes with nothing made; an answer
  that doesn't fit gets one sentence, then the question again. Trains (your usual line, both ways), Trip (the next
  Datebook plan, or the one Datebook's Show on wall sends), Weather (home, today) and Package (the next delivery) ask
  nothing. There's one Timer card: a second timer joins it, three or more show the two that end soonest and "+1
  more", tapping it lists each with its own Stop, and it goes blank when the last ends; the Alarm card works the same
  way. Each type has its own spot (Timer and Alarm top right; Buses, Trains, Weather and Custom over Next Trains;
  Clock, Countdown, Scores and Package bottom right; Trip over the Next card; List as the side card); cards sharing a
  spot take turns, newest first. The Buses card puts each bus on its line where the live feed says it is (and leaves
  off one it doesn't know); the College Ave quick pick draws the buses on a little College Ave street map. Close hides
  a Timer, Alarm or Study timer (it goes on, and comes back for a new one) and empties any other; filled cards close
  by themselves after 3 hours. ★ Save on an opened card keeps it as a quick pick, named from its answers ("LX at The
  Yard"); hold a tile to delete its picks, and tell John to rename one. Custom is for anything else: John (or Claude
  Desktop) builds it from the wall's generic pieces (big number, line, list, rows, bar, chart, picture...), always
  named Custom. The card types are in `nestor/card_types.py` and `pages/wall/cardtypes.js`; what's up and the quick
  picks are kept in `data/card_types.json`. The old named cards were moved over once (backed up first to
  `data/wall_cards.before-card-types.json`) and are hidden until they're deleted.
- **When things go wrong:** if Nestor stops answering, the cards stay with their last information, dimmed, with
  "Reconnecting to Nestor…". The wall goes lite by itself (solid glass, only the hare and the weather moving, 15
  frames a second) when the board's chip passes 85 °C or the frames can't keep up, and back when things recover.
  `?lite=1` or `?lite=0` on the page's address forces it.

The pictures, the hare's poses and the Selawik font are in `nestor/pages/wall/`, with the cards' drawing kit
(`cardkit.js` and `cardkit.css`), which Claude Desktop's card previews use too. The page asks `/wall/state` for its
data every 20 seconds, and follows `/wall/live` (John, what's ringing, the night clock, timers) as it changes.

## The laptop demo

Nestor can run on a Windows laptop by itself, with no speaker, board, lights, Spotify or phone, to show what it does.
With `demo: true` in `config.yaml`:

- it speaks through the laptop's own speakers, and its web server only answers the laptop itself;
- the weather at home, the trains (a made-up Harbor Line from Elmwood to Harbor Street), the music (songs on the Now
  playing card, with no sound) and Datebook (a made-up week, with a pretend phone that does what John and the wall ask
  straight away) are stand-ins;
- everything else is real: John's answers from Claude, his cards, the weather in other cities, scores and web
  searches. The lights are left out of what John knows.

Use a separate copy of the repo for it: the demo writes its made-up week into `data/` each time it starts, over
whatever Datebook sent before, and forgets what was crossed off.

```bash
.venv/Scripts/python -m pip install time-machine
```

A `config.yaml` for the demo:

```yaml
demo: true
home_location: "Elmwood"
train_from: "EW"
train_to: "HS"
john: true
govee: false
spotify: false
github_watch: false
```

`.env` needs `ANTHROPIC_API_KEY` for John's answers. With `speech_to_text: openai` and an `OPENAI_API_KEY` he hears
through OpenAI; without the key he hears with Whisper on the laptop. Journeys need `GOOGLE_MAPS_KEY`, and John says so
when it's missing.

Start it with `.venv/Scripts/python -m nestor` and open `http://localhost:8765/demo`:

- **The wall** at its real size, with a time slider, jump buttons from Dawn to Bedtime and a button for each weather
  under it. The demo's clock is the whole program's clock, so the light, the night clock, reminders and the briefing
  all follow the time you pick.
- **A chat with John** beside it: type, hold the talk button (or the space bar), or switch on "Hey John". What's said
  either way shows in the chat, and follow-ups carry over between them.

The demo's code is in `nestor/demo/` and its page in `nestor/pages/demo/`.

## Claude Code and Claude Desktop

Claude Code and the Claude Desktop app on this PC can use Nestor's tools through `nestor_connector.py`, a small MCP
connector the Claude app starts by itself. A chat can then:
- read Datebook and add to it (your phone shows its usual prompt to confirm) or mark things done;
- speak on the speaker (held until morning in the sleeping period), and set reminders, timers and alarms;
- check trains and the briefing;
- control the lights, with the same back-and-forth over moods as John, and Spotify;
- set [John's rules](#johns-rules) for how he talks, shown as an artifact page;
- work the wall like John does, and make bigger wall cards: several pieces and sources, charts over the week,
  pictures, any size and slot. Claude shows two or three layouts in the chat, then your pick on a picture of the
  wall (drawn by the wall's own card kit, in its slot as the wall is now), and only puts it up when you say "push it"
  (the previews stay in that chat). When the kit can't draw something, Claude asks before writing custom code, every
  time; custom code works at any size, is boxed in on the wall with no internet of its own, and gets the card's
  values, their history over the last week and its size from Nestor, with new values handed to it as they come
  while it keeps running;
- see what's broken and fix it, with the repair tools:
  - `health`: every background job and data feed (weather, Datebook and its calendar, trains, Rutgers buses, music,
    GitHub alerts, reminders, heads-ups, timers, wall cards, the board's heat, lights, Hey John, the speaker, the
    wall) with its state, last success, last error and next run, like "weather: BROKEN. Last success Dec 7 6:00 AM.
    Last error Dec 8 6:00 AM: 503 Service Unavailable from Open-Meteo";
  - `logs`: the last lines of Nestor's log (`data/logs/nestor.log`), by job and by level, with keys, tokens and
    passwords hidden;
  - `refresh`: run a feed now (weather, trains, buses, music, GitHub, cards) and get its result or its error;
  - `restart`: start one part again, reading `config.yaml` and `.env` afresh, or the whole service (only where the
    board's service starts Nestor again; the chat waits and shows its health once it's back);
  - `config_check`: which settings, keys and sign-ins are there, missing or were refused (never their values), and
    whether `home_location` is a place the weather service knows;
  - `clear_cache`: drop one feed's kept data (weather, buses, trains, cards, speech) so it's fetched fresh.

  They only touch Nestor's own parts and its `data/` and `cache/` folders: no shell commands, no other files, no
  secrets read out. Every fix is noted in `data/logs/repairs.log` and in the recent alerts ("Claude ran refresh on
  weather"). John doesn't have these tools.

John's memory stays John's: chats can't read or change it. The connector passes every call to Nestor's web API, so
Nestor has to be running.

**Setup (once):**
- **Claude Code:**
  ```bash
  claude mcp add --scope user nestor -- "C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe" "C:/Vibes/Datebook/Google Home/nestor_connector.py"
  ```
- **Claude Desktop:** Settings, then Developer, then **Edit Config**, and add:
  ```json
  {"mcpServers": {"nestor": {"command": "C:/Vibes/Datebook/Google Home/.venv/Scripts/python.exe",
                             "args": ["C:/Vibes/Datebook/Google Home/nestor_connector.py"]}}}
  ```
  Then quit Claude Desktop fully (from the tray icon) and open it again.

**Nestor on another computer** (e.g. the Tinker Board): set `nestor_url` in `config.yaml` on this PC (e.g.
`http://192.168.1.30:8765`), run `python -m nestor --pair` on that computer, then here:
`.venv/Scripts/python nestor_connector.py --pair 123456`. The pairing is kept in `data/connector_token.json`. A paired
computer never counts as your phone being home.

## API

Nestor's web server (port 8765, home network only) is also how the phone page, Datebook and the wall display talk to
it. Everything is JSON.

| Request | What it does |
|---|---|
| `POST /speak` `{"text", "wait"}` | Speak straight away |
| `POST /alert` `{"text", "source", "expires", "key"}` | Speak an alert (see below) |
| `GET /alerts?limit=20` | Recent alerts, newest first, with what happened to each (`status`) |
| `GET /reminders` | One-off, repeating and today's reminders |
| `POST /reminders` `{"text", "at"}` or `{"text", "when": "tomorrow 6pm"}` | Add a one-off reminder |
| `DELETE /reminders/<id>` | Delete a one-off reminder |
| `GET /briefing?day=tomorrow` | The briefing as data and text (`day` is `today` unless given) |
| `POST /briefing` `{"day", "wait"}` | Speak the briefing |
| `POST /start-my-day` | End the sleeping period, speak the day ahead, then what was held overnight |
| `POST /goodnight` | Speak tomorrow's preview, then start the sleeping period until quiet hours end |
| `GET /timers` | Timers and alarms set, when each rings, and what's ringing |
| `GET /study` | The study session: where it is, what's left, blocks done |
| `POST /timers/stop`, `POST /timers/snooze` | Stop or snooze what's ringing |
| `DELETE /timers/<id>` | Cancel a timer or alarm |
| `GET /lights/strip` | What the wall's light strip shows now, in 15 colours, for the gaming loft (it only reads) |
| `GET /music` | What's playing on Spotify: track, artists, album, album art URL, progress and device |
| `GET /spotify/login` | Sign Nestor in to Spotify (open it in a browser on the PC) |
| `GET /tools`, `POST /tools/<name>` | The connector's tools, and running one (body: its input) |
| `GET /health` | Is Nestor running, which speaker, and since when |
| `GET /screen` | The wall display's page (shown full-screen on the Tinker Board's 7-inch screen) |
| `GET /wall/live` | The wall's live feed (Server-Sent Events): John's state, what's ringing, the sleeping period, the first alarm, timers and a bigger screen John opened |
| `GET /wall/state` | Everything the wall shows: weather and sun times, the next event, Later today, list counts, trains, now playing and men's foil |
| `POST /pair`, `DELETE /pair`, `/datebook/...` | The Datebook link (see [Datebook](#datebook)) |

An alert is spoken straight away, or held during quiet hours and played when they end. Two optional fields change that:
- **`expires`**: a date and time, like `2026-11-17T18:40:00` (a time zone is allowed). If the alert can't be spoken by
  then, it's dropped instead of played late.
- **`key`**: an alert with the same key as one in the last 12 hours isn't spoken again.

The answer's `status` says what happened: `spoken`, `held`, `dropped` or `repeat`. Alerts with `"source": "datebook"`
are tidied for speaking ("6:37 PM · 20 min drive" is read as "6:37 PM, 20 minute drive").

## Datebook

Nestor and the [Datebook](https://github.com/adenkushnir/text-to-calendar) Android app work together on the home
Wi-Fi. Nothing goes over the internet, and away from home Datebook simply doesn't send anything.

**Finding Nestor:** Nestor announces itself on the network as `_nestor._tcp` (mDNS), so Datebook finds it with no
address to type, also after Nestor moves to another computer.

**Pairing**, once per phone:

```bash
.venv/Scripts/python -m nestor --pair
```

This prints a 6-digit code that works for 10 minutes (5 wrong tries and it stops working). Type it in Datebook under
Settings > Nestor. Datebook gets a token it sends with every call. Nestor keeps only a fingerprint of it, in
`data/paired.json`; delete that file to unpair every phone. Pages on the same computer as Nestor (the wall display)
need no token.

| Request | What it does |
|---|---|
| `POST /pair` `{"code", "device"}` | Pair with the code; answers `{"token"}` |
| `DELETE /pair` | Unpair the phone whose token is sent |
| `PUT /datebook/state` | Datebook sends its whole snapshot; it replaces the last one |
| `GET /datebook/state` | The snapshot, plus `connected`, `updated`, `stale` (no update for 24 hours) and `phone_home` |
| `GET /datebook/events` | The snapshot as a live feed (Server-Sent Events), for the wall display |
| `POST /datebook/actions` | Ask the phone to do something (from the wall display or Hey John) |
| `GET /datebook/actions?wait=50` | Datebook collects the waiting actions, holding the request open up to 50 seconds |
| `POST /moods/chat` `{"chat", "text", "lights", "showing"}` | One message in Datebook's mood chat (`"chat": ""` starts one); answers `{"chat", "reply", "choices", "done", "look"}` |

Datebook calls send `Authorization: Bearer <token>`.

**The snapshot** (every part is optional; dates are `2026-11-20`, times `2026-11-20T19:00`):

```json
{
  "waiting": [{"id": 12, "title": "Dinner at Luigi's", "start": "2026-11-20T19:00", "end": "", "all_day": false,
               "place": "Luigi's, 12 Main St", "from": "Jake", "kind": "event", "change": ""}],
  "lists": {
    "packages": [{"id": 6, "title": "Cleats", "carrier": "UPS", "number": "1Z...", "track_url": "https://...",
                  "expected": "2026-11-19"}],
    "bills": [{"id": 4, "title": "Electric bill", "due": "2026-11-20"}],
    "assignments": [{"id": 5, "title": "CS essay", "due": "2026-11-21T23:59"}],
    "trips": [{"id": 3, "title": "Chicago", "start": "2026-12-04", "end": "2026-12-07"}]
  },
  "notes": [{"id": 9, "text": "Gate code 4412"}],
  "reminders": [{"id": 7, "text": "Call the dentist", "at": "2026-11-18T09:00"}],
  "trip": {"from": "NB", "to": "NY", "from_name": "New Brunswick", "to_name": "New York Penn Station"},
  "events": [{"id": "88-1795107600", "title": "Soccer", "start": "2026-11-18T09:00", "end": "2026-11-18T10:30",
              "all_day": false, "place": "Field 3, Buccleuch Park", "calendar": "Personal", "from": "Coach Dan",
              "bring": "cleats, $20", "confirmation": "", "track_url": "", "leave_by": "2026-11-18T08:35",
              "travel": "20 min drive", "train": {"departs": "08:12", "from": "New Brunswick", "to": "New York Penn"}}],
  "fencing": [{"name": "Junior Men's Foil", "where": "November NAC · Columbus", "start": "2026-11-21T08:00",
               "end": "2026-11-22", "live": false, "stage": "", "live_from": "2026-11-21T08:00",
               "live_until": "2026-11-21T16:00"}]
}
```

An event's `train` is the NJ Transit train Datebook picked for its leave-by (the wall shows its live status on the Next
card). `fencing` is this week's men's foil schedule, each event on the day it shows (today while it's on), with today's
stage and when its stream is on (the wall marks it LIVE then).

`events` are your calendar events from today to 14 days ahead, from the phone's calendars Datebook uses. This is
how Nestor knows your calendar, with no Google login of its own. All-day events have just a date (`"start":
"2026-11-18"`).

**Event heads-ups:** while your phone is home, Nestor says "In 10 minutes: CS lecture." before each event with a
time. All-day events and events Datebook already sends a leave-by for are skipped. Set the minutes with
`event_heads_up_minutes` in `config.yaml` (0 turns it off).

**Is the phone home?** Every call Datebook makes with its token counts. Its waiting request for actions repeats
about every 50 seconds while it's on the home Wi-Fi, so the phone counts as home if it called in the last 5
minutes.

**Actions** wait for the phone for up to 10 minutes, then are dropped, so an old tap never pops up later:
- `{"action": "add", "id": 12}`: Datebook shows its Add to calendar? prompt for that plan.
- `{"action": "ignore", "id": 12}`: Datebook ignores the plan.
- `{"action": "done", "id": 4}`: marks a bill, assignment or reminder done.
- `{"action": "new_plan", "text": "dinner with Sam Friday at 7"}`: Datebook reads it like a typed note and shows the
  prompt.

## Status

Milestones 1 (speaking), 2 (alerts), 3 (reminders and briefing) and 4 (the calendar from Datebook) are done, and
Nestor's side of the Datebook link is ready. Hey John (milestone 5) is being tested: talking, Datebook,
reminders, timers, alarms, trains, start my day and goodnight.

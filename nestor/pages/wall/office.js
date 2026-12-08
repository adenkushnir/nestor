// John's office: a full-screen noir scene over the wall. John sits at his desk in the pose that fits what Claude Code is
// doing on the PC (typing while it works, his phone ringing when it asks you something), under a slim strip with the
// time, the weather and the next plan, and over a tab for each Claude session. Things to tap: the lamp, the radio, the
// filing cabinet, the phone, John, a tab, and the door (which leaves). John answers taps out loud on the speaker (Nestor
// picks his line); nothing he says is written on the screen. It opens with a tap on the hare or by asking John, steps
// aside for anything that rings and for the bigger screens, and gives way to the night clock.
const OFFICE_POSES = ["sit", "typing", "phone", "feet", "rain", "file", "dozing", "lampoff"];
const OFFICE_FADE_MS = 900;  // One pose fades into the next over this long
const OFFICE_NOTE_MS = 15000;  // Claude's question, and the cabinet's list, stay up this long
const OFFICE_ASIDE_MS = 30000;  // The office steps aside this long for a card John puts up
const OFFICE_TABS = 3;  // More sessions than this share a "+2 more" tab
// Where things are in the picture (px on the 800 by 480 screen): each tap spot's left, top, width and height, the
// middle of the phone (for its rings) and John's eyes (for their flare)
const OFFICE_SPOTS = {lamp: [240, 205, 72, 80], radio: [96, 150, 88, 80], cabinet: [76, 266, 96, 96],
  phone: [498, 266, 76, 68], john: [356, 170, 94, 120], door: [684, 120, 92, 250]};
const OFFICE_PHONE = [536, 300];
const OFFICE_EYES = [[391, 203], [415, 203]];
const office = {open: false, pose: "", lampOff: false, reading: "", noteUntil: 0, cabinetUntil: 0, asideUntil: 0,
  commandSeen: null, built: false, pictures: [], drawn: "", strip: ""};

// What Claude Code is doing, as Nestor's live feed last said (an empty office until it has)
function officeData() {
  return live.office || {sessions: [], closed: [], pose: ""};
}

// The office's mood from its sessions: one that needs you wins, then one working, then one just done; else "idle"
function officeMode(sessions) {
  // The most pressing state first
  for (const state of ["needs", "working", "done"]) {
    // Any session in it decides
    if (sessions.some((session) => session.state === state)) {
      return state;
    }
  }
  return "idle";
}

// The session whose question is up (the one tapped, while it still needs you and its note's time runs), or undefined
function officeReading(sessions) {
  return sessions.find((session) => session.id === office.reading && session.state === "needs" &&
    Date.now() < office.noteUntil);
}

// John's pose now: one forced from the test page, on the phone while Claude's question is up, typing while Claude
// works, otherwise at his desk (in the dark when the lamp is off)
function officePose() {
  const info = officeData();

  // The first that applies
  if (info.pose && OFFICE_POSES.includes(info.pose)) {
    return info.pose;
  } else if (officeReading(info.sessions)) {
    return "phone";
  } else if (officeMode(info.sessions) === "working") {
    return "typing";
  }
  return office.lampOff ? "lampoff" : "sit";
}

// Return true if the office is on screen: open, with nothing it steps aside for (a ring, a bigger screen, a card John
// just put up)
function officeShowing() {
  return office.open && !live.ringing && !big.open && Date.now() > office.asideUntil;
}

// A time as the wall shows it: "9:41 PM"
function officeClock(moment) {
  return `${moment.getHours() % 12 || 12}:${String(moment.getMinutes()).padStart(2, "0")} ` +
    `${moment.getHours() < 12 ? "AM" : "PM"}`;
}

// The picture file for a pose
function officePicture(pose) {
  return `url('screen/img/office-${pose}.webp')`;
}

// Fade John into a pose: the new picture fades in over the one showing (at once in the lite look, and when the office
// has just opened)
function showOfficePose(pose) {
  const base = document.getElementById("officeBase");
  const top = document.getElementById("officeTop");

  // Already in that pose
  if (pose === office.pose) {
    return;
  }
  base.style.backgroundImage = office.pose ? officePicture(office.pose) : "none";
  top.style.transition = "none";
  top.style.opacity = "0";
  top.style.backgroundImage = officePicture(pose);
  void top.offsetWidth;  // so the fade starts from clear
  top.style.transition = wall.lite || !office.pose ? "none" : `opacity ${OFFICE_FADE_MS}ms ease-in-out`;
  top.style.opacity = "1";
  office.pose = pose;
}

// Build the office's layers once: the two pictures a fade needs, the lamp's dark, the tap spots, what's drawn over the
// scene and the strip; every pose's picture is fetched now, so the first fade to it doesn't wait
function buildOffice() {
  const spots = Object.entries(OFFICE_SPOTS).map(([name, [left, top, width, height]]) =>
    `<div class="ospot" data-office="${name}" style="left:${left}px;top:${top}px;width:${width}px;` +
    `height:${height}px"></div>`).join("");
  document.getElementById("office").innerHTML = '<div class="opose" id="officeBase"></div>' +
    '<div class="opose" id="officeTop"></div><div class="odim" id="officeDim"></div>' + spots +
    '<div id="officeOver"></div><div class="ostrip" id="officeStrip"></div>';
  office.pictures = OFFICE_POSES.map((pose) => {
    const picture = new Image();
    picture.src = `screen/img/office-${pose}.webp`;
    return picture;
  });
  office.built = true;
}

// The strip along the top: the time, the weather, timers counting down and the next plan
function officeStrip() {
  const now = new Date();
  const weather = data && data.weather;
  const next = data && data.next;
  const sky = weather && weather.temp !== null ? `<span>${esc(weather.temp)}° · ${esc(weather.words)}` +
    `${weather.rain_from ? ` · ${esc(weather.rain_from)}` : ""}</span>` : "";
  const timers = live.timers.slice(0, 2).map((timer) => `<span class="otimer">${esc(timer.label)} ` +
    `${clockLeft((Date.parse(timer.ends) - now.getTime()) / 1000)}</span>`).join("");
  const plan = next ? `Next: ${esc(next.title)} · ${esc(next.time)} ${esc(next.ampm)}` : data ? "Nothing else today" :
    "";
  return `<span class="oclock">${officeClock(now)}</span>${sky}${timers}<span class="onext">${plan}</span>`;
}

// The tabs along the bottom, one for each Claude session (the ones that need you first), and "+2 more" past three
function officeTabs(sessions) {
  const order = {needs: 0, working: 1, done: 2};
  const words = {working: "working", needs: "needs you", done: "done"};
  const sorted = [...sessions].sort((first, second) => order[first.state] - order[second.state]);
  const more = sorted.length - OFFICE_TABS;
  return '<div class="otabs">' + sorted.slice(0, OFFICE_TABS).map((session) => `<div class="otab ${session.state}" ` +
    `data-osession="${esc(session.id)}"><span class="oproject">${esc(session.project)}</span>` +
    `<span class="ostate"> · ${words[session.state]}</span></div>`).join("") +
    (more > 0 ? `<div class="otab more">+${more} more</div>` : "") + "</div>";
}

// The phone's rings and the flare in John's eyes while Claude waits for you
function officeRings() {
  const [phoneX, phoneY] = OFFICE_PHONE;
  const eyes = OFFICE_EYES.map(([eyeX, eyeY]) => `<div class="oeye" style="left:${eyeX}px;top:${eyeY}px"></div>`);
  return `<div class="oring" style="left:${phoneX}px;top:${phoneY}px"></div>` +
    `<div class="oring late" style="left:${phoneX}px;top:${phoneY}px"></div>${eyes.join("")}`;
}

// The paper with what Claude asks in a session
function officeNote(session) {
  return `<div class="opaper onote" data-office="paper"><b>${esc(session.project)}: Claude asks</b>` +
    `<div>${esc(session.question || "Claude needs you at the PC.")}</div></div>`;
}

// The filing cabinet's paper: what Claude finished today, newest first
function officeCabinet(closed) {
  const rows = closed.slice(0, 6).map((item) => `<div>${esc(item.project)}, ${esc(item.time)}</div>`).join("");
  return `<div class="opaper ocabinet" data-office="paper"><b>Closed today</b>` +
    `${rows || "<div>Nothing yet.</div>"}</div>`;
}

// Step aside for a card John just put up on the wall (ones sent before the page loaded are only noted)
function officeAside() {
  const commands = live.commands || [];
  const last = commands.length ? commands[commands.length - 1].id : 0;

  // The first look only notes where the commands are; after that a new card moves the office out of the way
  if (office.commandSeen === null) {
    office.commandSeen = last;
  } else if (last > office.commandSeen) {
    // Only a card needs the room
    if (commands.some((command) => command.id > office.commandSeen && command.action === "card")) {
      office.asideUntil = Date.now() + OFFICE_ASIDE_MS;
    }
    office.commandSeen = last;
  }
}

// Draw the office (every second and with each live update): John's pose, the lamp's dark, the strip, and over the
// scene the phone's rings, the papers and the tabs. The scene behind rests while it shows.
function drawOffice() {
  const holder = document.getElementById("office");

  // The night clock takes over: the office closes under it
  if (office.open && nightShowing()) {
    office.open = false;
  }
  officeAside();
  const showing = officeShowing();
  holder.classList.toggle("open", showing);
  wall.office = showing;

  // Nothing to draw while it's away
  if (!showing) {
    return;
  }

  // The layers are built the first time it shows
  if (!office.built) {
    buildOffice();
  }
  const info = officeData();
  const reading = officeReading(info.sessions);
  const pose = officePose();
  showOfficePose(pose);
  document.getElementById("officeDim").style.opacity = office.lampOff && pose !== "lampoff" ? "0.45" : "0";
  const strip = officeStrip();
  const over = (officeMode(info.sessions) === "needs" && !reading ? officeRings() : "") +
    (reading ? officeNote(reading) : "") + (Date.now() < office.cabinetUntil ? officeCabinet(info.closed) : "") +
    officeTabs(info.sessions);

  // Only a change is drawn again (so the phone's rings don't start over every second)
  if (strip !== office.strip) {
    document.getElementById("officeStrip").innerHTML = strip;
    office.strip = strip;
  }

  // The same for what's over the scene
  if (over !== office.drawn) {
    document.getElementById("officeOver").innerHTML = over;
    office.drawn = over;
  }
}

// Open the office over the wall, as it is when John has just sat down: lamp on, no papers
function openOffice() {
  // A bigger screen makes way
  if (big.open) {
    closeBig();
  }
  Object.assign(office, {open: true, pose: "", lampOff: false, reading: "", noteUntil: 0, cabinetUntil: 0,
    asideUntil: 0});
  drawOffice();
}

// Leave the office (its door) and go back to the wall
function closeOffice() {
  office.open = false;
  drawOffice();
}

// Have John answer a tap out loud on the speaker: Nestor picks his line for what was tapped ("john", "tab", "phone",
// "lamp" or "radio", with the session it's about)
async function officeTell(what, session) {
  // A failed call says so rather than nothing
  try {
    const reply = await fetch("/office/tap", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({what, session: session || ""}), signal: AbortSignal.timeout(10000)});

    // Nestor refused
    if (!reply.ok) {
      showToast("Nestor didn't answer; try again");
    }
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// Pick up the phone for a session that needs you: John goes on the phone, reads its question out loud and a paper
// shows it (a second tap hangs up)
function officeRead(session) {
  const up = office.reading === session.id && Date.now() < office.noteUntil;
  office.reading = session.id;
  office.noteUntil = up ? 0 : Date.now() + OFFICE_NOTE_MS;

  // Picking up reads the question; hanging up says nothing
  if (!up) {
    officeTell("phone", session.id);
  }
}

// A tap in the office: a tab, the door, a paper, the lamp, the radio, the filing cabinet, the phone or John
function officeTap(event) {
  const spot = event.target.closest("[data-office]");
  const tab = event.target.closest("[data-osession]");
  const what = spot ? spot.dataset.office : "";
  const info = officeData();
  const needing = info.sessions.filter((session) => session.state === "needs");
  const tabbed = tab ? info.sessions.find((session) => session.id === tab.dataset.osession) : null;

  // A tab reads its question or has John say a line about it; the rest are the things in the room
  if (tabbed && tabbed.state === "needs") {
    officeRead(tabbed);
  } else if (tabbed) {
    officeTell("tab", tabbed.id);
  } else if (what === "door") {
    office.open = false;
  } else if (what === "paper") {
    office.noteUntil = 0;
    office.cabinetUntil = 0;
  } else if (what === "lamp") {
    office.lampOff = !office.lampOff;

    // He only has something to say about the dark
    if (office.lampOff) {
      officeTell("lamp");
    }
  } else if (what === "radio") {
    officeTell("radio");
  } else if (what === "cabinet") {
    office.cabinetUntil = Date.now() < office.cabinetUntil ? 0 : Date.now() + OFFICE_NOTE_MS;
  } else if (what === "phone" && needing.length) {
    officeRead(needing[0]);
  } else if (what === "phone") {
    officeTell("phone");
  } else if (what === "john") {
    officeTell("john");
  }
  drawOffice();
}

// Return true if a tap landed on the hare out on the roof (with a little room around him for a finger)
function overHare(event) {
  const box = document.getElementById("screen").getBoundingClientRect();
  const x = event.clientX - box.left;
  const y = event.clientY - box.top;
  return !wall.night && Math.abs(x - hare.x) <= 40 && y >= hare.y - hare.tall - 20 && y <= hare.y + 16;
}

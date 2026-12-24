// John's office: a full-screen noir scene over the wall. John sits at his desk in the pose that fits what Claude Code is
// doing on the PC (typing while it works, his phone ringing when it asks you something), under a slim strip with the
// time, the weather and the next plan, and over a tab for each Claude session. Things to tap: the lamp, the radio, the
// filing cabinet, the phone, the record player (plays or pauses Spotify), John, a tab, and the door (which leaves).
// John answers taps out loud on the speaker (Nestor picks his line); nothing he says is written on the screen. Rain
// runs down the window, a car's lights pass now and then, the lamp flickers, and a record spins while music plays.
// John himself moves: a quiet patch for his pose plays all the time (breathing, typing, reading, dozing), a talking
// one over it while words play on the speaker (his mouth closing in the pauses between his phrases); and the ceiling
// fan turns. Those are patches cut from short video clips, laid over the still pictures.
// It opens with a tap on the hare or by asking John, steps aside for anything that rings and for the bigger screens,
// and gives way to the night clock; cards John puts up while it's open show over it.
const OFFICE_POSES = ["sit", "typing", "phone", "feet", "rain", "file", "dozing", "lampoff"];
const OFFICE_FADE_MS = 900;  // One pose fades into the next over this long
const OFFICE_NOTE_MS = 15000;  // Claude's question, and the cabinet's list, stay up this long
const OFFICE_MUSIC_MS = 8000;  // A tap on the record player is believed this long, until Nestor's next look at Spotify
const OFFICE_TABS = 3;  // More sessions than this share a "+2 more" tab
const OFFICE_CLIP_FADE_MS = 400;  // John's moving patch fades in and out over this long
const OFFICE_SHEET_ACROSS = 12;  // A sheet of frames has this many across, and shows this many a second
const OFFICE_FRAME_MS = 1000 / OFFICE_SHEET_ACROSS;  // While words play, John's talking patch steps this often
const OFFICE_MOUTH_LEAD = 0.1;  // His mouth opens this many seconds before a phrase's first word
const OFFICE_TURN_FIRST_MS = 5000;  // A patch that plays only now and then first plays this long into its pose,
const OFFICE_TURN_WAIT_MS = 52000;
const OFFICE_OPEN_AFTER_MS = 60000;  // Claude has worked this long before the office opens by itself
const OFFICE_CLOSE_AFTER_MS = 60000;  // An office that opened by itself stays this long after Claude's work is over  // and then waits this long between plays
// John's moving patches: for each, the pose it plays over, whether he talks in it (a quiet patch plays all the time in
// its pose, a talking one over it while words play), the sheet's rows of frames (a row a second) and its box on the
// screen (left, top, width, height). One marked nowAndThen plays once through and then waits, so John sits still
// between its plays.
const OFFICE_CLIPS = {
  idle: {pose: "sit", talks: false, rows: 8, box: [309, 85, 164, 240], nowAndThen: true},
  talk: {pose: "sit", talks: true, rows: 7, box: [308, 83, 176, 230]},
  typing: {pose: "typing", talks: false, rows: 6, box: [278, 87, 238, 246]},
  typetalk: {pose: "typing", talks: true, rows: 8, box: [311, 86, 178, 242]},
  phone: {pose: "phone", talks: true, rows: 8, box: [307, 83, 184, 238]},
  file: {pose: "file", talks: false, rows: 8, box: [306, 83, 196, 246]},
  filetalk: {pose: "file", talks: true, rows: 7, box: [308, 84, 180, 198]},
  feet: {pose: "feet", talks: false, rows: 8, box: [308, 92, 276, 242]},
  feettalk: {pose: "feet", talks: true, rows: 7, box: [309, 92, 182, 230]},
  rain: {pose: "rain", talks: false, rows: 8, box: [307, 84, 182, 238]},
  raintalk: {pose: "rain", talks: true, rows: 8, box: [309, 87, 196, 134]},
  dozing: {pose: "dozing", talks: false, rows: 8, box: [285, 92, 206, 232]},
  dozingtalk: {pose: "dozing", talks: true, rows: 7, box: [291, 115, 204, 210]},
  lampofftalk: {pose: "lampoff", talks: true, rows: 8, box: [308, 85, 182, 226]}};
// For each talking patch, its frames in order: 1 where John's mouth is closed (he waits on one in a pause), 0 where
// it's open. In the rain he has his back to you, so any frame will do; typing, his mouth can't be followed.
const OFFICE_SHUT = {
  talk: "111111100011110011000011000011111110000000101001100011000111111100100011001000001111",
  typetalk: "0".repeat(96),
  phone: "010100001001100000100000001010001111111101000000000000011010000000000101101010001010000011111111",
  filetalk: "100100111000001110001001001111110011011000110101100111110011111101001000110000111111",
  feettalk: "111100000000011110110000010010111110000001111011111000110100111110000110001000011111",
  raintalk: "1".repeat(96),
  dozingtalk: "111111000011011001110010110000001111111010001100110110110011111110110110011001111111",
  lampofftalk: "110010000000011010110010111111001000100000110100110011001001111100101100011111111000100110000111"};
const OFFICE_FAN = {rows: 8, box: [290, 16, 220, 50]};  // The ceiling fan's patch, the same in every pose
// Where things are in the picture (px on the 800 by 480 office picture): each tap spot's left, top, width and height, the
// middle of the phone (for its rings) and John's eyes (for their flare)
const OFFICE_SPOTS = {lamp: [240, 205, 72, 80], radio: [96, 150, 88, 80], cabinet: [76, 266, 96, 96],
  phone: [498, 266, 76, 68], record: [594, 232, 76, 72], john: [356, 170, 94, 120], door: [684, 120, 92, 250]};
const OFFICE_PHONE = [536, 300];
const OFFICE_EYES = [[391, 203], [415, 203]];
// The window's glass that shows around John in each pose, as shapes inside the rain's box (which starts at 320,130):
// the rain is cut to them, so it never falls across his ears or his chair
const OFFICE_PANE = " M173 57 L257 57 L257 137 L173 137 Z";
const OFFICE_SIT_GLASS = "M1 1 L34 1 L36 20 L42 40 L50 57 L55 64 L17 64 L13 72 L12 137 L1 137 Z M66 1 L95 1 L90 27 " +
  "L87 47 L80 53 L74 53 L71 47 L69 27 Z M129 1 L158 1 L158 137 L152 137 L151 72 L147 65 L111 65 L111 57 L116 40 " +
  "L124 20 Z" + OFFICE_PANE;
const OFFICE_GLASS = {sit: OFFICE_SIT_GLASS, file: OFFICE_SIT_GLASS, lampoff: OFFICE_SIT_GLASS,
  typing: "M1 1 L27 1 L29 20 L35 40 L43 57 L45 64 L17 64 L13 72 L12 137 L1 137 Z M66 1 L105 1 L89 27 L78 46 L73 51 " +
    "L69 49 L68 27 Z M140 1 L158 1 L158 137 L152 137 L151 72 L147 65 L109 65 L107 53 L125 27 Z" + OFFICE_PANE,
  phone: "M1 1 L34 1 L36 20 L42 40 L50 57 L55 64 L17 64 L13 72 L12 137 L1 137 Z M66 1 L95 1 L90 27 L87 47 L80 53 " +
    "L74 53 L71 47 L69 27 Z M129 1 L158 1 L158 137 L152 137 L151 72 L147 65 L133 65 L131 59 L111 59 L111 57 " +
    "L116 40 L124 20 Z" + OFFICE_PANE,
  feet: "M1 1 L35 1 L39 20 L44 40 L52 57 L55 63 L17 67 L12 75 L11 137 L1 137 Z M67 1 L95 1 L91 27 L87 46 L80 51 " +
    "L75 51 L71 46 L71 27 Z M133 1 L158 1 L158 69 L155 69 L148 63 L113 63 L113 56 L125 27 Z M173 57 L257 57 " +
    "L257 137 L247 137 L247 82 L173 82 Z",
  rain: "M1 1 L33 1 L36 20 L42 37 L49 50 L51 60 L22 63 L14 72 L13 137 L1 137 Z M66 1 L92 1 L86 27 L81 42 L77 47 " +
    "L71 47 L67 42 L67 27 Z M129 1 L158 1 L158 137 L152 137 L151 73 L146 63 L107 60 L107 52 L117 27 Z" + OFFICE_PANE,
  dozing: "M1 44 L12 62 L12 137 L1 137 Z M35 1 L127 1 L114 10 L97 28 L83 29 L64 28 L56 13 L35 3 Z M158 16 L158 137 " +
    "L152 137 L151 72 L147 65 L124 65 L124 57 L143 35 L157 16 Z" + OFFICE_PANE};
// Drops that run down the glass: each one's left and top in the rain's box, how long its run takes and how far in it
// starts (seconds)
const OFFICE_DROPS = [[8, 20, 6.5, 1], [16, 58, 5, 3.4], [26, 12, 7.5, 5], [138, 30, 5.5, 2.2], [148, 70, 6, 0.4],
  [186, 66, 4.5, 2.8], [204, 84, 7, 4.6], [226, 62, 5.5, 1.6], [244, 90, 6.5, 3.9]];
const office = {open: false, pose: "", lampOff: false, reading: "", noteUntil: 0, cabinetUntil: 0, openedAt: 0,
  music: "", musicUntil: 0, rainTimer: 0, clips: {quiet: "", talk: ""}, clipTimers: {quiet: 0, talk: 0}, speechId: 0,
  speechAt: 0, talkFrame: 0, talkTimer: 0, turnTimer: 0, turnPlaying: false, built: false, pictures: [], drawn: "",
  strip: "", auto: false, offered: false, idleAt: 0, art: ""};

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

// Open the office by itself when Claude's work calls for it (a session that needs you, or one that has worked for a
// minute), once for each stretch of work, so an office closed by hand stays closed; and go back to the wall a minute
// after the work is over, but only from an office that opened by itself
function officeByItself() {
  const sessions = officeData().sessions;
  const active = sessions.some((session) => session.state !== "done");
  const wanted = sessions.some((session) => session.state === "needs" || (session.state === "working" &&
    Date.now() - new Date(session.started) >= OFFICE_OPEN_AFTER_MS));

  // A stretch of work that's over lets the next one open the office again; one that calls for it opens it once
  if (!active) {
    office.offered = false;
  } else if (wanted && !office.offered) {
    office.offered = true;

    // Not over the night clock, not while Aden games (the loft's Claude chip says so instead), and not when it's
    // open already
    if (!office.open && !nightShowing() && !gaming.open) {
      openOffice();
      office.auto = true;
    }
  }

  // The wait to leave runs only while an office that opened by itself has no work left
  if (active || !office.open || !office.auto) {
    office.idleAt = 0;
  } else if (!office.idleAt) {
    office.idleAt = Date.now();
  } else if (Date.now() - office.idleAt >= OFFICE_CLOSE_AFTER_MS) {
    office.open = false;
  }
}

// Return true if the office is on screen: open, with nothing it steps aside for (a ring, a bigger screen)
function officeShowing() {
  return office.open && !live.ringing && !big.open;
}

// The music as the office sees it: "playing", "paused" (by a tap on the record player here) or "" (nothing on). A
// tap's own answer counts for a few seconds, until Nestor has looked at Spotify again.
function officeMusic() {
  // A fresh tap knows best; then what Nestor says is playing; a pause made here stays until something plays
  if (Date.now() < office.musicUntil) {
    return office.music;
  } else if (data && data.music) {
    office.music = "playing";
  } else if (office.music === "playing") {
    office.music = "";
  }
  return office.music;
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
  officeRain(pose, !office.pose);
  office.pose = pose;
}

// Cut the rain to the glass around John's new pose: it fades out while the pictures cross-fade and comes back once
// he has settled (at once when the office has just opened)
function officeRain(pose, atOnce) {
  const rain = document.getElementById("officeRain");
  rain.style.opacity = "0";
  clearTimeout(office.rainTimer);
  office.rainTimer = setTimeout(() => {
    rain.style.clipPath = `path('${OFFICE_GLASS[pose]}')`;
    rain.style.opacity = "1";
  }, atOnce ? 0 : OFFICE_FADE_MS);
}

// The moving patch for a pose, the quiet one or the talking one: its name, or "" if there's none (or in the lite look)
function officeClipFor(pose, talks) {
  // The lite look keeps John still
  if (wall.lite) {
    return "";
  }
  return Object.keys(OFFICE_CLIPS).find((name) => OFFICE_CLIPS[name].pose === pose &&
    OFFICE_CLIPS[name].talks === talks) || "";
}

// Return the quiet patch that plays over John's pose right now. One that plays only now and then takes turns, a play
// and a long wait, for as long as the office shows its pose; "" while it waits.
function officeQuietNow(pose) {
  const name = officeClipFor(pose, false);

  // Any other patch plays all the time, and the turns stop
  if (!name || !OFFICE_CLIPS[name].nowAndThen) {
    clearTimeout(office.turnTimer);
    Object.assign(office, {turnTimer: 0, turnPlaying: false});
    return name;
  }

  // The turns start with a short wait
  if (!office.turnTimer) {
    officeTurn(name, false, OFFICE_TURN_FIRST_MS);
  }
  return office.turnPlaying ? name : "";
}

// Start a now-and-then patch's play or its wait; when that's over the other one starts and the office is drawn
// again, unless the office has gone away (then the turns start afresh the next time it's drawn)
function officeTurn(name, playing, lasts) {
  office.turnPlaying = playing;
  office.turnTimer = setTimeout(() => {
    office.turnTimer = 0;
    office.turnPlaying = false;

    // Only an office on the screen keeps taking turns
    if (officeShowing()) {
      officeTurn(name, !playing, playing ? OFFICE_TURN_WAIT_MS : OFFICE_CLIPS[name].rows * 1000);
      drawOffice();
    }
  }, lasts);
}

// Play one of John's moving patches of a kind ("quiet" or "talk"; "" for none): whatever plays of that kind fades out,
// then the new one starts from its first frame (which matches the still picture) and fades in, after the wait a
// pose's cross-fade needs (at once when there's nothing to wait for)
function showOfficeClip(kind, name, wait) {
  const names = Object.keys(OFFICE_CLIPS).filter((each) => OFFICE_CLIPS[each].talks === (kind === "talk"));
  const fading = office.clips[kind] ? OFFICE_CLIP_FADE_MS : 0;

  // Already playing it
  if (name === office.clips[kind]) {
    return;
  }
  office.clips[kind] = name;
  clearTimeout(office.clipTimers[kind]);

  // A talking patch starts from its first frame, where his mouth is closed
  if (kind === "talk" && name) {
    office.talkFrame = 0;
    showOfficeTalkFrame();
  }

  // Every patch of the kind fades out first
  for (const each of names) {
    document.getElementById(`officeClip-${each}`).style.opacity = "0";
  }
  office.clipTimers[kind] = setTimeout(() => {
    // The faded ones stop; the wanted one starts and fades in
    for (const each of names) {
      const patch = document.getElementById(`officeClip-${each}`);
      patch.classList.toggle("on", each === name);

      // Only the wanted one shows
      if (each === name) {
        void patch.offsetWidth;  // so the fade starts from clear
        patch.style.opacity = "1";
      }
    }
  }, Math.max(wait, fading));
}

// Return true if John is in the middle of a phrase right now: words are playing, and this moment isn't in a pause
// between them (a message that came without its timings counts as one long phrase)
function officeSaying() {
  const speech = live.speech || {id: 0, spans: []};

  // Nothing is playing
  if (!live.speaking) {
    return false;
  }

  // A new message's clock starts when the wall first hears of it
  if (speech.id !== office.speechId) {
    Object.assign(office, {speechId: speech.id, speechAt: Date.now()});
  }
  const into = (Date.now() - office.speechAt) / 1000;
  return !speech.spans.length || speech.spans.some(([start, end]) => into >= start - OFFICE_MOUTH_LEAD && into <= end);
}

// Put John's talking patch on the frame it's at: the sheet slides behind the patch's window
function showOfficeTalkFrame() {
  const patch = document.getElementById(`officeClip-${office.clips.talk}`);
  const [, , width, height] = OFFICE_CLIPS[office.clips.talk].box;
  patch.querySelector("img").style.transform = `translateX(-${(office.talkFrame % OFFICE_SHEET_ACROSS) * width}px)`;
  patch.querySelector("div").style.transform =
    `translateY(-${Math.floor(office.talkFrame / OFFICE_SHEET_ACROSS) * height}px)`;
}

// Return which way a talking patch steps in a pause, from the frame it's on: 0 once John's mouth is closed, or 1
// (on) or -1 (back) toward the nearest frame where it is; a patch with no such frame just runs on
function officeShutStep(shut, frame) {
  // Look a frame further each way until one has his mouth closed
  for (let away = 0; away <= shut.length / 2; away++) {
    // The frame ahead wins a tie
    if (shut[(frame + away) % shut.length] === "1") {
      return Math.sign(away);
    } else if (shut[(frame - away + shut.length) % shut.length] === "1") {
      return -1;
    }
  }
  return 1;
}

// Step John's talking patch, twelve times a second while words play: through a phrase it runs on, and in a pause it
// goes to the nearest frame with his mouth closed and waits there. It stops itself when the words do.
function officeTalkStep() {
  const clip = OFFICE_CLIPS[office.clips.talk];

  // The words are over
  if (!live.speaking) {
    clearInterval(office.talkTimer);
    office.talkTimer = 0;
    return;
  }

  // A patch that's up moves, unless he's pausing with his mouth closed
  if (clip) {
    const frames = clip.rows * OFFICE_SHEET_ACROSS;
    const step = officeSaying() ? 1 : officeShutStep(OFFICE_SHUT[office.clips.talk], office.talkFrame);
    office.talkFrame = (office.talkFrame + step + frames) % frames;
    showOfficeTalkFrame();
  }
}

// A moving patch's layers: a small window on the screen with a sheet of frames stepping behind it, across a row every
// second and down a row after each (the styles do the stepping); extra is its other classes
function officeSheet(id, extra, picture, {rows, box: [left, top, width, height]}) {
  return `<div class="osheet${extra}" id="${id}" style="left:${left}px;top:${top}px;width:${width}px;` +
    `height:${height}px;--oacross:-${OFFICE_SHEET_ACROSS * width}px;--odown:-${rows * height}px">` +
    `<div style="animation-duration:${rows}s;animation-timing-function:steps(${rows})">` +
    `<img src="screen/img/${picture}.webp" alt=""></div></div>`;
}

// A see-through tile of rain streaks for the window, as a picture the styles can repeat: thin bright lines of
// different lengths, each whole inside the tile so it repeats without a seam
function officeRainTile(width, height, count, longest) {
  let lines = "";

  // Each streak: somewhere in the tile, some longer and brighter than others
  for (let i = 0; i < count; i++) {
    const length = longest * (0.45 + 0.55 * Math.random());
    const x = (1 + Math.random() * (width - 2)).toFixed(1);
    const y = Math.random() * (height - length);
    lines += `<line x1="${x}" y1="${y.toFixed(1)}" x2="${x}" y2="${(y + length).toFixed(1)}" ` +
      `stroke-opacity="${(0.25 + 0.45 * Math.random()).toFixed(2)}"/>`;
  }
  const picture = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" stroke="#fff" ` +
    `stroke-linecap="round">${lines}</svg>`;
  return `url('data:image/svg+xml,${encodeURIComponent(picture)}')`;  // single quotes: it goes inside style="..."
}

// Build the office's layers once: the two pictures a fade needs, the turning fan, the rain on the window (two layers
// of streaks and a few drops), John's moving patches, a passing car's lights, the lamp's flicker and its dark, the tap
// spots, what's drawn over the scene and the strip; every pose's picture is fetched now, so the first fade to it
// doesn't wait
function buildOffice() {
  const drops = OFFICE_DROPS.map(([left, top, seconds, into]) => `<i class="odrop" style="left:${left}px;` +
    `top:${top}px;animation-duration:${seconds}s;animation-delay:-${into}s"></i>`).join("");
  const rain = '<div class="orain" id="officeRain" style="opacity:0"><div class="ostreaks far">' +
    `<i style="background-image:${officeRainTile(90, 150, 16, 16)}"></i></div><div class="ostreaks near">` +
    `<i style="background-image:${officeRainTile(110, 190, 12, 30)}"></i></div>${drops}</div>`;
  const spots = Object.entries(OFFICE_SPOTS).map(([name, [left, top, width, height]]) =>
    `<div class="ospot" data-office="${name}" style="left:${left}px;top:${top}px;width:${width}px;` +
    `height:${height}px"></div>`).join("");
  const clips = Object.entries(OFFICE_CLIPS).map(([name, clip]) =>
    officeSheet(`officeClip-${name}`, clip.talks ? " otalk" : "", `office-move-${name}`, clip)).join("");
  document.getElementById("office").innerHTML = '<div class="opicture"><div class="opose" id="officeBase"></div>' +
    `<div class="opose" id="officeTop"></div>${officeSheet("officeFan", " ofan on", "office-fan", OFFICE_FAN)}` +
    `${rain}${clips}<div class="osweep"></div>` +
    '<div class="oflick" id="officeFlick"></div><div class="odim" id="officeDim"></div>' + spots +
    '<div id="officeOver"></div></div><div class="ostrip" id="officeStrip"></div>';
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
  const music = data && data.music;
  const song = music && officeMusic() === "playing" ? `<span class="osong">♪ ${esc(music.track)}` +
    `${music.artists.length ? ` · ${esc(music.artists[0])}` : ""}</span>` : "";
  return `<span class="oclock">${officeClock(now)}</span>${sky}${timers}${song}<span class="onext">${plan}</span>`;
}

// The record over the record player, with the song's album cover as its label: it spins while Spotify plays, and sits
// still when the music was paused from here (nothing shows when nothing is on)
function officeRecord(music) {
  // Nothing on the turntable
  if (!music) {
    return "";
  }

  // The cover of what plays now is kept, so a paused record still wears it
  if (data && data.music) {
    office.art = data.music.art || "";
  }
  const cover = office.art ? ` style="background-image:url('${esc(office.art)}')"` : "";
  return `<div class="odisc${music === "paused" ? " still" : ""}"><i${cover}></i></div>`;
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

// Draw the office (every second and with each live update): John's pose and his moving patches (the talking one
// while words play), the lamp's dark, the strip, and over the scene the phone's rings, the record, the papers and
// the tabs. The scene behind rests while it shows, and the wall's cards come up over it.
function drawOffice() {
  const holder = document.getElementById("office");
  officeByItself();

  // The night clock takes over: the office closes under it
  if (office.open && nightShowing()) {
    office.open = false;
  }
  const showing = officeShowing();
  holder.classList.toggle("open", showing);
  document.getElementById("cardlayer").classList.toggle("overoffice", showing);
  document.getElementById("screen").classList.toggle("officeup", showing);  // the wall under it isn't drawn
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
  const wait = pose === office.pose || !office.pose ? 0 : OFFICE_FADE_MS;  // a cross-fade has to finish first
  showOfficePose(pose);
  showOfficeClip("quiet", officeQuietNow(pose), wait);
  showOfficeClip("talk", live.speaking ? officeClipFor(pose, true) : "", wait);

  // The talking patch steps while words play
  if (live.speaking && !office.talkTimer) {
    office.talkTimer = setInterval(officeTalkStep, OFFICE_FRAME_MS);
  }
  document.getElementById("officeDim").style.opacity = office.lampOff && pose !== "lampoff" ? "0.45" : "0";
  document.getElementById("officeFlick").style.display = office.lampOff || pose === "lampoff" ? "none" : "";
  const strip = officeStrip();
  const over = (officeMode(info.sessions) === "needs" && !reading ? officeRings() : "") + officeRecord(officeMusic()) +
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
    openedAt: Date.now(), auto: false});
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

// A tap on the record player: pause Spotify if it's playing, otherwise carry on where it left off. The record follows
// Nestor's answer at once, and the wall asks again shortly for the song.
async function officeSpin() {
  // A failed call, or Spotify's refusal, says why rather than nothing
  try {
    const reply = await fetch("/office/tap", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({what: "record"}), signal: AbortSignal.timeout(10000)});
    const answer = await reply.json();

    // Playing or paused now, or the reason it isn't
    if (reply.ok) {
      Object.assign(office, {music: answer.music, musicUntil: Date.now() + OFFICE_MUSIC_MS});
      drawOffice();
      setTimeout(refresh, 2500);
      setTimeout(refresh, OFFICE_MUSIC_MS - 1000);
    } else {
      showToast(answer.error || "Nestor didn't answer; try again");
    }
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// A tap in the office: a tab, the door, a paper, the lamp, the radio, the record player, the filing cabinet, the phone
// or John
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
  } else if (what === "record") {
    officeSpin();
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
  const x = (event.clientX - box.left) / screenScale;
  const y = (event.clientY - box.top) / screenScale;
  return !wall.night && Math.abs(x - hare.x) <= 40 && y >= hare.y - hare.tall - 20 && y <= hare.y + 16;
}

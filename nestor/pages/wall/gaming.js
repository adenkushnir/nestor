// John's gaming loft: a full-screen scene over the wall while Aden games. John sits still at his three monitors in
// his loft in the glass city, in the light of the day and the weather, with sky traffic and the weather moving outside.
// The monitors play Aden's GIFs (one clip on all three, a new one every 12 seconds), the left one shows the album
// cover while music plays, and the desk and ceiling strips show what the real wall strip shows (read only: the loft
// never changes the lights). A glassy strip along the top has the time, Home, the song, Claude's chip and the next
// plan. It opens by asking John or a tap on the laptop by the tree (laptop.js), closes with Home, by asking John or at
// the wall's dark-screen time; alarms show the ring card over it, and cards John puts up show on top.
const GAMING_CLIP_SECONDS = 12;  // The monitors change to another GIF this often
const GAMING_STRIP_MS = 250;  // The real strip's colours are asked for this often while the loft shows
const GAMING_EASE = 0.2;  // Each frame the drawn strip moves this share of the way to the real one
const GAMING_FADE_MS = 1300;  // A new room (light or weather) fades in over this long
const GAMING_OFF = [21, 23, 30];  // A strip that's off looks this dark
const GAMING_SEGMENTS = 15;
const GAMING_LIGHTS = ["morning", "midday", "golden", "sunset", "bluehour", "night"];
// The sky traffic: each flyer's height, the stretch of glass it crosses (left, width), how long a crossing takes and
// how far in it starts (seconds), its light and its way (normal is left to right)
const GAMING_FLYERS = [[150, 0, 740, 26, 4, "#ff5a5a", "normal"], [228, 0, 740, 34, 20, "#fff2c0", "reverse"],
  [120, 977, 303, 16, 9, "#9fe8ff", "normal"], [262, 977, 303, 21, 2, "#ff5a5a", "reverse"],
  [95, 0, 740, 48, 30, "#d7f7ff", "normal"]];
// Drops running down the glass in the rain: each one's left and top, how long its run takes and how far in it starts
const GAMING_DROPS = [[46, 120, 7.4, 2.1], [131, 34, 9.2, 6.5], [214, 172, 6.1, 0.8], [302, 88, 10.3, 4.4],
  [377, 15, 5.6, 8.9], [455, 140, 8.1, 3.3], [538, 61, 6.9, 9.7], [611, 190, 9.8, 1.6], [694, 12, 7.7, 5.2],
  [1012, 97, 6.4, 7.1], [1083, 158, 8.8, 0.4], [1160, 39, 5.9, 3.8], [1236, 121, 10.1, 6.0]];
const gaming = {open: false, openedAt: 0, built: false, clips: [], clip: "", clipTimer: 0, stripTimer: 0, frame: 0,
  asking: false, strip: null, drawnColours: null, wantedColours: null, room: "", fadeTimer: 0, outside: "",
  bar: "", ring: "", cover: ""};

// Return true if the loft is on screen: open, with nothing over it that it steps aside for (a bigger screen, John's
// office opened from its Claude chip)
function gamingShowing() {
  return gaming.open && !big.open && !officeShowing();
}

// The room's name for the light and the weather now: "night-wet", "midday-clear", ...
function gamingRoom() {
  const lightName = GAMING_LIGHTS.includes(light.name) ? light.name : "night";
  return `${lightName}-${byId(WEATHERS, wall.weather).picture}`;
}

// Build the loft's layers once: the room (two, for a fade), the outside, the monitors, the desk strip, John, the top
// strip with the ceiling strip glowing through its glass, and the ring card's dim
function buildGaming() {
  const places = gaming.places || {};
  const screens = (places.screens || []).map((transform, index) => `<div class="gscreen" style="transform:` +
    `${transform}"><img class="gclip" alt="" id="gamingClip${index}">` +
    (index === 0 ? '<div class="gcover" id="gamingCover" hidden></div>' : "") + "</div>").join("");
  document.getElementById("gaming").innerHTML = '<div class="gpicture"><div class="groom" id="gamingRoom"></div>' +
    '<div class="groom top" id="gamingRoomTop"></div><div class="gmask goutside" id="gamingOutside"></div>' +
    `${screens}<div class="gmask gdesk"><canvas id="gamingDesk" width="${GAMING_SEGMENTS}" height="1"></canvas>` +
    '</div><img class="gjohn" id="gamingJohn" alt=""><div class="geye"></div><div class="gglass"></div>' +
    `<div class="gmask gceiling"><canvas id="gamingCeiling" width="${GAMING_SEGMENTS}" height="1"></canvas></div>` +
    '<div class="gbar" id="gamingBar"></div></div><div class="gring" id="gamingRing"></div>';
  gaming.built = true;
}

// Fetch where the monitors sit (once) and the GIFs there are (each time the loft opens)
async function loadGaming() {
  // Without the places there's no loft to show (nor a Home to leave it by): back to the wall
  try {
    gaming.places = await gamingPlaces();
  } catch (error) {
    closeGaming();
    showToast("The gaming screen didn't load; try again");
    return;
  }

  // Without the GIFs the monitors stay dark
  try {
    const reply = await fetch("/gaming/clips", {signal: AbortSignal.timeout(10000)});
    gaming.clips = reply.ok ? (await reply.json()).clips : [];
  } catch (error) {
    gaming.clips = gaming.clips || [];
  }
  clearInterval(gaming.clipTimer);  // the monitors start on what there is now, not at the next change
  gaming.clipTimer = 0;
  drawGaming();
}

// Put another GIF on the monitors (one that isn't showing, when there's a choice)
function nextGamingClip() {
  const choices = gaming.clips.filter((name) => name !== gaming.clip);
  gaming.clip = choices.length ? choices[Math.floor(Math.random() * choices.length)] : gaming.clips[0] || "";

  // Every monitor plays the same clip
  for (let index = 0; index < 3; index++) {
    const screen = document.getElementById(`gamingClip${index}`);

    // Only the monitors there are
    if (screen) {
      screen.src = gaming.clip ? `/gaming/clips/${encodeURIComponent(gaming.clip)}` : "";
      screen.hidden = !gaming.clip;
    }
  }
}

// The weather outside the glass: sky traffic always, and the weather's own fog bands, rain and drops, snow or
// storm flashes
function gamingOutside(weather) {
  const flyers = GAMING_FLYERS.map(([top, left, width, time, into, colour, way]) => `<div class="gflyer" ` +
    `style="top:${top}px;left:${left}px;width:${width}px"><i style="--time:${time}s;--delay:-${into}s;--way:${way};` +
    `background:${colour};box-shadow:0 0 6px 2px ${colour}"></i></div>`).join("");
  const drops = GAMING_DROPS.map(([left, top, time, into]) => `<i class="gdrop" style="left:${left}px;top:${top}px;` +
    `--time:${time}s;--delay:-${into}s"></i>`).join("");
  let weatherLayers = "";

  // Each weather brings its own
  if (weather === "fog") {
    weatherLayers = '<div class="gfog" style="top:140px;height:260px"></div><div class="gfog" style="top:330px;' +
      'height:220px;animation-duration:55s;animation-delay:-20s;animation-direction:alternate-reverse"></div>';
  } else if (weather === "rain" || weather === "storm") {
    weatherLayers = `<div class="grain ${weather === "storm" ? "storm" : "wet"}"></div>${drops}` +
      (weather === "storm" ? '<div class="gflash"></div>' : "");
  } else if (weather === "snow") {
    weatherLayers = '<div class="gsnow"></div>';
  }
  return flyers + weatherLayers;
}

// Show the room for the light and weather now: a new one fades in over the old, and John's layer changes with it
function showGamingRoom() {
  const room = gamingRoom();
  const base = document.getElementById("gamingRoom");
  const top = document.getElementById("gamingRoomTop");

  // Nothing new
  if (room === gaming.room) {
    return;
  }
  const picture = `url('screen/img/gaming/room-${room}.webp')`;
  clearTimeout(gaming.fadeTimer);

  // The first room shows at once; a later one fades in over the one before
  if (!gaming.room || wall.lite) {
    base.style.backgroundImage = picture;
    top.style.opacity = "0";
    document.getElementById("gamingJohn").src = `screen/img/gaming/john-${room}.webp`;
  } else {
    top.style.backgroundImage = picture;
    top.style.opacity = "1";
    gaming.fadeTimer = setTimeout(() => {
      base.style.backgroundImage = picture;
      document.getElementById("gamingJohn").src = `screen/img/gaming/john-${room}.webp`;
      top.style.transition = "none";
      top.style.opacity = "0";
      void top.offsetWidth;  // so the next fade starts from clear
      top.style.transition = "";
    }, GAMING_FADE_MS);
  }
  gaming.room = room;
}

// "3:07" for a number of seconds
function gamingMinutes(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

// The album cover on the left monitor while music plays (the GIFs come back when it stops)
function showGamingCover() {
  const cover = document.getElementById("gamingCover");
  const music = data && data.music;

  // Only a monitor that's there, and nothing playing hides the cover
  if (!cover) {
    return;
  } else if (!music) {
    cover.hidden = true;
    gaming.cover = "";
    return;
  }
  const played = (music.progress_ms + (Date.now() - fetchedAt)) / 1000;
  const length = music.duration_ms / 1000;
  const song = `${music.art}|${music.track}|${music.artists.join(",")}`;
  cover.hidden = false;

  // A new song is drawn again; the same one only moves its progress on
  if (song !== gaming.cover) {
    cover.innerHTML = (music.art ? `<img alt="" src="${esc(music.art)}">` : "") + '<div class="gfade"></div>' +
      `<div class="gsong"><span><b>${esc(music.track)}</b><em>${esc(music.artists[0] || "")}</em></span>` +
      '<div class="gprogress"><span id="gamingPlayed"></span><i><u id="gamingBarPlayed"></u></i>' +
      '<span id="gamingLength"></span></div></div>';
    gaming.cover = song;
  }
  document.getElementById("gamingPlayed").textContent = gamingMinutes(Math.min(played, length));
  document.getElementById("gamingLength").textContent = length ? gamingMinutes(length) : "";
  document.getElementById("gamingBarPlayed").style.width = length ? `${Math.min(100, 100 * played / length)}%` : "0";
}

// The top strip: the time and Home, the song in the middle, Claude's chip when a session needs Aden, and the next
// plan with how many more today (Datebook's plans only)
function gamingBar() {
  const now = new Date();
  const music = data && data.music;
  const next = data && data.next;
  const more = data ? (data.later || []).filter((row) => !row.tag).length : 0;
  const needs = officeData().sessions.some((session) => session.state === "needs");
  const eq = '<span class="geq">' + [6, 9, 12, 15].map((tall, index) =>
    `<i style="height:${tall}px;animation-duration:0.${6 + index}s"></i>`).join("") + "</span>";
  const song = music ? `${eq}<span>${esc(music.track)}${music.artists.length ? ` &mdash; ${esc(music.artists[0])}` :
    ""}</span>` : "";
  const plan = next ? `<b>NEXT</b> ${esc(next.title)} ${esc(next.time)} ${esc(next.ampm)}` +
    (more ? ` <em>+${more} more</em>` : "") : data ? "<em>Nothing else today</em>" : "";
  return `<span class="gclock">${now.getHours() % 12 || 12}:${String(now.getMinutes()).padStart(2, "0")}</span>` +
    '<span class="gchip ghome" data-gaming="home">&#8962; Home</span>' +
    `<span class="gplaying">${song}</span>` +
    (needs ? '<span class="gchip gclaude" data-gaming="claude">&#9742; Claude needs you</span>' : "") +
    `<span class="gnext">${plan}</span>`;
}

// Turn "#rrggbb" into [r, g, b]
function gamingRgb(hex) {
  const value = parseInt(String(hex).replace("#", ""), 16) || 0;
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

// The colours the strips should show now, from the real strip's last answer: its segments at its brightness, or dark
// when it's off; null when Nestor doesn't know the strip
function gamingWanted() {
  const strip = gaming.strip;

  // No strip known: the room's own picture shows
  if (!strip || strip.found === false) {
    return null;
  } else if (!strip.on) {
    return Array.from({length: GAMING_SEGMENTS}, () => GAMING_OFF);
  }
  const share = 0.35 + 0.65 * Math.min(100, Math.max(1, strip.brightness || 100)) / 100;
  return Array.from({length: GAMING_SEGMENTS}, (_, index) => {
    const colour = gamingRgb(strip.colors[index] || strip.colors[strip.colors.length - 1] || "#000000");
    return colour.map((part) => Math.round(part * share));
  });
}

// Ask Nestor what the real strip shows, four times a second while the loft shows (Nestor only reads the strip)
async function gamingStripPoll() {
  gaming.stripTimer = 0;
  gaming.asking = true;  // one question at a time

  // A loft that's gone stops asking
  if (!gamingShowing()) {
    gaming.asking = false;
    return;
  }

  // A failed answer keeps the last colours
  try {
    const reply = await fetch("/lights/strip", {signal: AbortSignal.timeout(3000)});

    // Only a real answer counts
    if (reply.ok) {
      gaming.strip = await reply.json();
    }
  } catch (error) {
    // Asked again shortly
  }
  gaming.asking = false;
  gaming.wantedColours = gamingWanted();

  // The strips start easing toward the new colours
  if (!gaming.frame) {
    gaming.frame = requestAnimationFrame(gamingStripStep);
  }
  gaming.stripTimer = setTimeout(gamingStripPoll, GAMING_STRIP_MS);
}

// Move the drawn strips a step toward the real one's colours and paint both (the ceiling strip is the same strip
// around the room); it stops once they've caught up
function gamingStripStep() {
  const wanted = gaming.wantedColours;
  const canvases = [document.getElementById("gamingDesk"), document.getElementById("gamingCeiling")];
  gaming.frame = 0;

  // Nothing known: the strips step back and the room's own picture shows
  if (!wanted || !canvases[0]) {
    // Each strip that's built
    for (const canvas of canvases.filter(Boolean)) {
      canvas.style.opacity = "0";
    }
    gaming.drawnColours = null;
    return;
  }
  const from = gaming.drawnColours || wanted;
  let moving = false;
  const drawn = wanted.map((colour, index) => colour.map((part, channel) => {
    const now = from[index][channel] + (part - from[index][channel]) * (wall.lite ? 1 : GAMING_EASE);

    // Close enough is there
    if (Math.abs(part - now) < 0.5) {
      return part;
    }
    moving = true;
    return now;
  }));
  gaming.drawnColours = drawn;
  const pixels = new ImageData(GAMING_SEGMENTS, 1);

  // Each segment's colour, fully opaque
  for (let index = 0; index < GAMING_SEGMENTS; index++) {
    pixels.data.set([...drawn[index].map(Math.round), 255], index * 4);
  }

  // Both strips show it
  for (const canvas of canvases) {
    canvas.getContext("2d").putImageData(pixels, 0, 0);
    canvas.style.opacity = "1";
  }

  // Still easing: another step next frame
  if (moving && gamingShowing()) {
    gaming.frame = requestAnimationFrame(gamingStripStep);
  }
}

// Draw the loft (every second, and when it opens or closes): it closes by itself at the wall's dark-screen time; the
// room for the light and weather, the outside, the cover, the top strip and the ring card over a dim loft. The wall
// behind rests while it shows, and the wall's cards come up over it.
function drawGaming() {
  const holder = document.getElementById("gaming");

  // The night clock or the screen turned off ends the gaming
  if (gaming.open && (nightShowing() || isOff())) {
    gaming.open = false;
  }
  const showing = gamingShowing();
  holder.classList.toggle("open", showing);
  document.getElementById("cardlayer").classList.toggle("overgaming", showing);
  document.getElementById("screen").classList.toggle("gamingup", showing);  // the wall under it isn't drawn
  wall.gaming = showing;

  // Nothing moves while it's away
  if (!showing) {
    clearInterval(gaming.clipTimer);
    clearTimeout(gaming.stripTimer);
    cancelAnimationFrame(gaming.frame);
    Object.assign(gaming, {clipTimer: 0, stripTimer: 0, frame: 0});
    return;
  }

  // Nothing to draw until the places are in
  if (!gaming.places) {
    return;
  }

  // The layers are built the first time it shows
  if (!gaming.built) {
    buildGaming();
    Object.assign(gaming, {room: "", outside: "", bar: "", ring: "", cover: "", drawnColours: null});
  }

  // The GIFs start, and change every 12 seconds
  if (!gaming.clipTimer) {
    nextGamingClip();
    gaming.clipTimer = setInterval(nextGamingClip, GAMING_CLIP_SECONDS * 1000);
  }

  // The real strip's colours start coming in
  if (!gaming.stripTimer && !gaming.asking) {
    gamingStripPoll();
  }
  showGamingRoom();

  // A new weather changes what moves outside
  if (wall.weather !== gaming.outside) {
    document.getElementById("gamingOutside").innerHTML = gamingOutside(wall.weather);
    gaming.outside = wall.weather;
  }
  showGamingCover();
  const bar = gamingBar();

  // Only a change is drawn again (so the chips' glow doesn't start over every second)
  if (bar !== gaming.bar) {
    document.getElementById("gamingBar").innerHTML = bar;
    gaming.bar = bar;
  }
  const ring = live.ringing ? ringCard() : "";
  const ringLayer = document.getElementById("gamingRing");
  ringLayer.classList.toggle("on", Boolean(ring));

  // The same for the ring card
  if (ring !== gaming.ring) {
    ringLayer.innerHTML = ring;
    gaming.ring = ring;
  }
}

// Open the loft over the wall (a bigger screen and John's office make way)
function openGaming() {
  // A bigger screen closes, and so does the office
  if (big.open) {
    closeBig();
  }
  office.open = false;
  Object.assign(gaming, {open: true, openedAt: Date.now()});
  drawOffice();
  drawGaming();
  loadGaming();
}

// Leave the loft and go back to the wall
function closeGaming() {
  gaming.open = false;
  drawGaming();
}

// A tap in the loft: Home leaves it, Claude's chip opens John's office over it (its door comes back here)
function gamingTap(event) {
  const spot = event.target.closest("[data-gaming]");
  const what = spot ? spot.dataset.gaming : "";

  // Only the chips do something
  if (what === "home") {
    closeGaming();
  } else if (what === "claude") {
    openOffice();
    drawGaming();
  }
}

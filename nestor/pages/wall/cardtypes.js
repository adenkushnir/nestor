// John's 13 card types on the wall: how each one is drawn, blank (dashed slots where its answers go) and filled in,
// at its real size; the asking screen (the blank card, John's question, quick picks in blue and choices in grey, and
// Cancel) while a card waits for an answer; and the card section's tiles. Nestor sends it all in live.cards.
const TYPE_ICONS = {timer: '<path d="M9 2h6M12 2v3M12 9v5l3 2"/><circle cx="12" cy="13.5" r="8"/>',
  study: '<path d="M12 6c-2-2-5-2-9-2v14c4 0 7 0 9 2 2-2 5-2 9-2V4c-4 0-7 0-9 2zM12 6v14"/>',
  alarm: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4"/>',
  buses: '<rect x="4" y="4" width="16" height="14" rx="3"/><path d="M4 12h16M7 18v2M17 18v2M8 15h.1M16 15h.1"/>',
  trains: '<rect x="6" y="3" width="12" height="14" rx="4"/><path d="M6 11h12M9 17l-3 4M15 17l3 4M9.5 14h.1M14.5 14h.1"/>',
  trip: '<circle cx="5" cy="18" r="2"/><circle cx="19" cy="6" r="2"/><path d="M7 18h7a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h7"/>',
  weather: '<path d="M7 18a4 4 0 1 1 .6-7.9A5.5 5.5 0 0 1 18 11.5 3.3 3.3 0 0 1 17.5 18z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
  countdown: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>',
  scores: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 5v14M7 10v4M17 10v4"/>',
  list: '<path d="M4 6l1.5 1.5L8 5M4 13l1.5 1.5L8 12M4 19h3M11 6h9M11 13h9M11 19h9"/>',
  package: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
  custom: '<path d="M12 5v14M5 12h14"/>'};
const TYPE_BOXES = {small: [321, 135], medium: [321, 210], wide: [436, 92], side: [330, 460], sheet: [780, 460]};
const BUS_TRACK_STOPS = 8;  // the Buses card's line shows this many stops before yours
const BUS_RED = "#e8364f";  // a route's colour when the timetable has none
const STEP_WORDS = {walk: "Walk", train: "Train", bus: "Bus", plane: "Flight", drive: "Drive"};
const ASKING_FIT = [440, 210];  // the most room the blank card has on the asking screen (bigger ones shrink)
let askingDrawn = "";  // what the asking screen last drew, so it's only drawn again when it changes
let typesUp = "";  // the type cards last put up, so only new ones glow

// An empty slot: a faint dashed box holding the place of one answer
function slotBlank(width, text = "–", style = "") {
  return `<span class="te" style="min-width:${width}px;${style}">${esc(text)}</span>`;
}

// An answer already given, else its empty slot
function filledOr(value, width, style = "") {
  return value ? esc(value) : slotBlank(width, "–", style);
}

// A card's frame: the glass box at its size with its plain name on top
function typeFrame(card, size, inner, extra = "") {
  const where = size === "side" ? "tside" : size === "sheet" ? "tsheet" : `compact c${size}`;
  return `<div class="glass cardbox tcard ${where}${extra}" data-cid="${esc(card.id)}" style="--k:${esc(card.colour)}">` +
    `<span class="tname">${esc(card.name)}</span>${inner}</div>`;
}

// Minutes from now to a time, at least 0
function minutesTo(iso) {
  return Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60000));
}

// A clock time as the cards write it: "7:30 PM"
function clockWords(moment) {
  return `${moment.getHours() % 12 || 12}:${String(moment.getMinutes()).padStart(2, "0")} ` +
    (moment.getHours() < 12 ? "AM" : "PM");
}

// The Timer card: one timer big with a level that drains as it runs out, two side by side, three or more as the two
// soonest and "+1 more"; blank once the last one ends
function timerCard(card) {
  const items = (card.data && card.data.items) || [];
  const now = Date.now();
  const left = (item) => Math.max(0, (Date.parse(item.ends) - now) / 1000);
  const level = (item) => item.total ? Math.min(100, 100 * left(item) / item.total) : 100;

  // Nothing on, one timer, or two and more
  if (!items.length) {
    return typeFrame(card, "small", `<div class="tabs tbig" style="left:12px;top:40px;font-size:62px">` +
      `${slotBlank(150, "– : – –")}</div>`);
  } else if (items.length === 1) {
    return typeFrame(card, "small", `<i class="tabs tlevel" style="height:${level(items[0])}%"></i>` +
      `<div class="tabs tbig" style="left:12px;top:40px;font-size:62px">${clockLeft(left(items[0]))}</div>` +
      `<div class="tabs tline" style="left:14px;top:106px">${esc(items[0].label)}</div>`);
  }
  const more = items.length > 2 ? `<div class="tabs tmut" style="right:12px;top:9px;font-size:14px">` +
    `+${items.length - 2} more</div>` : "";
  return typeFrame(card, "small", items.slice(0, 2).map((item, index) => `<div class="tabs" style="left:${index * 50}%;` +
    `top:0;width:50%;height:100%;${index ? "border-left:1px solid var(--edge)" : ""}">` +
    `<i class="tabs tlevel" style="height:${level(item)}%"></i><div class="tabs tbig" style="left:12px;top:44px;` +
    `font-size:42px">${clockLeft(left(item))}</div><div class="tabs tline" style="left:13px;top:94px;right:8px">` +
    `${esc(item.label)}</div></div>`).join("") + more);
}

// The Alarm card: the next alarm big with when it rings, and the next one after it in a corner
function alarmCard(card) {
  const items = (card.data && card.data.items) || [];
  const first = items[0];
  const sun = `<div class="tabs tsun${first ? " on" : ""}"></div>`;

  // Blank, or the next alarm
  if (!first) {
    return typeFrame(card, "small", sun + `<div class="tabs tbig" style="left:12px;top:40px;font-size:56px">` +
      `${slotBlank(150, "– : – –")}</div>`);
  }
  const then = items[1] ? `<div class="tabs tmut" style="right:12px;top:9px;font-size:14px">then ` +
    `${esc(items[1].clock)} ${esc(items[1].ampm)}${items.length > 2 ? ` · +${items.length - 2}` : ""}</div>` : "";
  const under = [first.label, first.when].filter(Boolean).join(", ");
  return typeFrame(card, "small", sun + then + `<div class="tabs tbig" style="left:12px;top:40px;font-size:56px">` +
    `${esc(first.clock)}<small style="font-size:22px"> ${esc(first.ampm)}</small></div>` +
    `<div class="tabs tline" style="left:14px;top:104px;right:120px">${esc(under)}</div>`);
}

// A route's coloured bullet ("LX" in red)
function routeBullet(route, colour, small) {
  const tint = colour ? `#${String(colour).replace("#", "")}` : BUS_RED;
  return `<span class="tbullet${small ? " small" : ""}" style="background:${esc(tint)}">${esc(route)}</span>`;
}

// A stop's name without its brackets: "The Yard (Scott Hall)" → "The Yard"
function stopShort(name) {
  return String(name || "").replace(/\s*\(.*\)/, "");
}

// The Buses card: the route and stop, a line with your stop at its end and the buses on their way (where the live feed
// says they are; a bus it doesn't know is left off the line), and the minutes until the next ones
function busesCard(card) {
  const found = card.data || null;
  const answers = card.answers || {};

  // The street look (College Ave) has its own drawing
  if (found && found.layout === "street") {
    return streetCard(card, found);
  }
  const buses = found ? found.buses : [];
  const first = buses[0];
  const route = answers.route && answers.route !== "any" ? answers.route : first ? first.route : "";
  const colour = first ? first.color : "";
  const bullet = route ? routeBullet(route, colour) : slotBlank(52, "–", "height:36px;line-height:34px");
  const stop = found ? stopShort(found.stop) : stopShort(answers.stop);
  const track = buses.slice(0, 3).filter((bus) => bus.away !== null && bus.away <= BUS_TRACK_STOPS).map((bus) =>
    `<i class="tabs tbus" style="left:${(1 - bus.away / BUS_TRACK_STOPS) * 86}%"></i>`).join("");
  const minutes = first ? minutesTo(first.due) : null;
  const big = !found ? slotBlank(64, "–") : !first ? "–" : minutes ? String(minutes) : "Now";
  const late = first && first.late > 0 ? `<div class="twarn">${first.late} min late</div>` : "";
  const later = buses.slice(1, 3).map((bus) => (answers.route === "any" ? `${bus.route} ` : "") +
    (minutesTo(bus.due) || "now"));
  const lastMinutes = buses.length > 1 ? minutesTo(buses[Math.min(2, buses.length - 1)].due) : 0;
  const then = !found ? "" : !first ? "No more buses" : later.length ? `then ${later.join(answers.route === "any" ?
    " · " : " and ")}${lastMinutes ? " min" : ""}` : "";
  return typeFrame(card, "medium", `<div class="tflex" style="gap:10px;margin-top:9px">${bullet}<b class="tstop">` +
    `${stop ? esc(stop) : slotBlank(170)}</b></div><div class="ttrack${found ? " on" : ""}"><i class="tabs tline1">` +
    `</i><i class="tabs tstopdot"></i>${track}</div><div class="tflex" style="align-items:flex-end;gap:10px">` +
    `<div class="tbig" style="font-size:58px">${big}</div><div style="font-size:18px;padding-bottom:4px">` +
    `${first && minutes ? "min" : ""}</div><div class="tmut" style="margin-left:auto;text-align:right;font-size:17px;` +
    `padding-bottom:3px">${late}${esc(then)}</div></div>`);
}

// Where a bus is along the street from the first stop to yours (0 to 1), or null when it's off it
function alongStreet(spot, from, to) {
  // Only buses with a spot, on a street with both ends
  if (!spot || !from || !to) {
    return null;
  }
  const dx = to[1] - from[1];
  const dy = to[0] - from[0];
  const along = ((spot[1] - from[1]) * dx + (spot[0] - from[0]) * dy) / (dx * dx + dy * dy);
  const off = Math.abs((spot[1] - from[1]) * dy - (spot[0] - from[0]) * dx) / Math.hypot(dx, dy);
  return along >= -0.05 && along <= 1.05 && off < 0.003 ? Math.min(1, Math.max(0, along)) : null;
}

// The Buses card's street look (College Ave): a little street map from the first stop to yours with the buses on it
// in their routes' colours, and the next arrivals under it
function streetCard(card, found) {
  const pills = found.buses.map((bus) => [bus, alongStreet(bus.spot, found.from_spot, found.stop_spot)])
    .filter((pair) => pair[1] !== null).map(([bus, along]) => {
      const x = 26 + along * 250;
      const tint = bus.color ? `#${String(bus.color).replace("#", "")}` : BUS_RED;
      return `<g transform="translate(${x - 15} 47)"><rect width="30" height="16" rx="5" fill="${esc(tint)}"/>` +
        `<text x="15" y="12" text-anchor="middle" font-size="10" font-weight="700" fill="#fff">${esc(bus.route)}` +
        "</text></g>";
    }).join("");
  const tiles = found.buses.slice(0, 3).map((bus) => {
    const minutes = minutesTo(bus.due);
    return `<div class="tstreettile">${routeBullet(bus.route, bus.color, true)}<b>${minutes ? `${minutes}` : "Now"}` +
      `</b>${minutes ? "<span>min</span>" : ""}</div>`;
  }).join("") || '<div class="tmut" style="font-size:16px">No more buses</div>';
  const map = '<svg class="tabs tstreet" viewBox="0 0 305 92" width="305" height="92">' +
    '<rect width="305" height="92" rx="8" fill="#f4f1ea"/><text x="10" y="17" font-size="11" font-weight="800" ' +
    'letter-spacing="1.5" fill="#c0392b">COLLEGE AVE</text>' +
    [90, 150, 210].map((x) => `<path d="M${x} 30V86" stroke="#e4ddcf" stroke-width="7"/>`).join("") +
    '<path d="M14 55H291" stroke="#d6cdbb" stroke-width="12" stroke-linecap="round"/>' +
    '<path d="M18 55H287" stroke="#fff" stroke-width="1.5" stroke-dasharray="6 6"/>' +
    '<circle cx="26" cy="55" r="7" fill="#fff" stroke="#1c2a3a" stroke-width="3"/>' +
    '<circle cx="276" cy="55" r="7" fill="#c0392b" stroke="#fff" stroke-width="3"/>' +
    `<text x="10" y="82" font-size="10" fill="#1c2a3a">${esc(stopShort(found.from_stop || ""))}</text>` +
    `<text x="295" y="82" font-size="10" font-weight="700" text-anchor="end" fill="#1c2a3a">` +
    `${esc(stopShort(found.stop))}</text>${pills}</svg>`;
  return typeFrame(card, "medium", `${map}<div class="tabs tflex" style="left:12px;right:12px;top:156px;gap:8px">` +
    `${tiles}</div>`);
}

// The Trains card: your usual line both ways, the next three trains each way, and a late train said in the corner
function trainsCard(card) {
  const ways = card.data ? card.data.ways : null;
  const blankRow = '<div class="ttrainrow"><div class="tmut" style="font-size:15px">To ' + slotBlank(110) +
    '</div><div class="tflex tsp" style="margin-top:2px">' + [84, 56, 56].map((width, index) =>
    `<span style="font-size:${index ? 20 : 31}px">${slotBlank(width, "– : –")}</span>`).join("") + "</div></div>";

  // Blank, nothing to show, or both ways
  if (!ways) {
    return typeFrame(card, "medium", `<div style="margin-top:10px">${blankRow}${blankRow}</div>`);
  } else if (!ways.length) {
    return typeFrame(card, "medium", '<div class="tmut" style="margin-top:40px;font-size:18px">No usual trip set in ' +
      "Datebook</div>");
  }
  const late = ways.flatMap((way) => way.rows).find((row) => row.late);
  const rows = ways.map((way) => `<div class="ttrainrow"><div class="tmut" style="font-size:15px">To ` +
    `${esc(way.to)}</div><div class="tflex tsp" style="margin-top:2px">` + (way.rows.length ? way.rows.slice(0, 3)
      .map((row, index) => `<span class="${row.late ? "twarn" : index ? "tmut" : ""}" style="font-size:` +
      `${index ? 20 : 31}px;${index ? "" : "font-weight:600"}">${esc(row.time)}</span>`).join("") :
      '<span class="tmut" style="font-size:20px">No more trains tonight</span>') + "</div></div>").join("");
  const note = late ? `<div class="tabs twarn" style="right:13px;top:10px;font-size:14px;font-weight:600">` +
    `${esc(late.time)} ${esc(late.status)}</div>` : "";
  return typeFrame(card, "medium", `<div style="margin-top:10px">${rows}</div>${note}`);
}

// When to leave for a trip, as the Trip card says it: "Leave now", "Leave in 25 min", or "Leave by 5:10 PM"
function leaveWords(trip) {
  const match = /Leave by (\d+):(\d+) (AM|PM)/.exec(trip.leave || "");

  // Now, soon, or at a time (a trip with no leave time says how far off it is)
  if (trip.urgent) {
    return "Leave <b class=\"tk\">now</b>";
  } else if (!match) {
    return esc(trip.soon || "");
  }
  const leave = new Date();
  leave.setHours(Number(match[1]) % 12 + (match[3] === "PM" ? 12 : 0), Number(match[2]), 0, 0);
  const minutes = Math.round((leave - Date.now()) / 60000);
  return minutes >= 0 && minutes < 60 ? `Leave in <span class="tk">${minutes} min</span>` :
    `Leave by ${esc(match[0].slice(9))}`;
}

// The Trip card: when to leave, and the trip's steps along a line (the plan itself last)
function tripCard(card) {
  const trip = card.data ? card.data.trip : undefined;
  const blankSteps = [0, 1, 2, 3].map((index) => `<div class="tstep${index < 3 ? " grow" : ""}"><i class="tdot ` +
    `blank"></i>${index < 3 ? '<i class="tjoin blank"></i>' : ""}<span>${slotBlank(54)}</span></div>`).join("");

  // Blank, nothing coming, or the trip
  if (trip === undefined) {
    return typeFrame(card, "wide", `<div class="tabs" style="right:13px;top:8px;font-size:16px;font-weight:600">` +
      `Leave in ${slotBlank(60)}</div><div class="tabs tflex" style="left:13px;right:13px;top:38px">${blankSteps}` +
      "</div>");
  } else if (!trip) {
    return typeFrame(card, "wide", '<div class="tabs tmut" style="left:13px;top:42px;font-size:17px">No plans coming ' +
      "up in Datebook</div>");
  }
  const steps = trip.steps.length > 4 ? trip.steps.slice(0, 3).concat(trip.steps.slice(-1)) : trip.steps;
  const drawn = steps.map((step, index) => {
    const last = index === steps.length - 1;
    const word = last ? step.title : STEP_WORDS[step.kind] || step.title.split(" ")[0];
    return `<div class="tstep${last ? " last" : " grow"}"><i class="tdot${last ? " end" : ""}"></i>` +
      `${last ? "" : `<i class="tjoin${step.kind === "train" ? " thick" : ""}"></i>`}<span>${esc(word)} ` +
      `<span class="tmut">${esc(step.time)}</span></span></div>`;
  }).join("");
  return typeFrame(card, "wide", `<div class="tabs" style="right:13px;top:8px;font-size:16px;font-weight:600">` +
    `${leaveWords(trip)}</div><div class="tabs tflex" style="left:13px;right:13px;top:38px">${drawn}</div>`);
}

// The Weather card: now, the day's words, high and low, and how the temperature goes over the next 12 hours
function weatherCard(card) {
  const found = card.data;
  const hours = found ? found.hours : [];
  const temps = hours.map((hour) => hour.temp);
  const middle = temps.length ? (Math.max(...temps) + Math.min(...temps)) / 2 : 0;
  const span = Math.max(8, temps.length ? Math.max(...temps) - Math.min(...temps) : 0);  // a calm day stays calm
  const top = middle + span / 2;
  const points = found ? temps.map((temp, index) => `${12 + index * 46},${6 + (top - temp) / span * 46}`).join(" ") :
    [40, 31, 20, 14, 18, 30, 44].map((y, index) => `${12 + index * 46},${y + 6}`).join(" ");
  const words = found ? `${esc(found.words)}${found.rain >= 30 ? `, ${found.rain}% rain` : ""}<br>` +
    `<span class="tmut">High ${found.high}, low ${found.low}</span>` : `${slotBlank(120)}<br>` +
    slotBlank(120, "–", "margin-top:5px");
  const place = found && !found.home ? `<div class="tabs tmut" style="right:12px;top:9px;font-size:14px">` +
    `${esc(found.place)}</div>` : "";
  const labels = found ? hours.map((hour) => hour.hour) : ["–", "–", "–", "–", "–", "–", "–"];
  return typeFrame(card, "medium", `${place}<div class="tflex" style="gap:14px;margin-top:8px"><div class="tbig" ` +
    `style="font-size:64px">${found ? `${found.temp}°` : slotBlank(96, "–°")}</div><div style="font-size:18px">` +
    `${words}</div></div><svg width="297" height="62" style="display:block;margin-top:9px" viewBox="0 0 300 62">` +
    `<polyline points="${points}" fill="none" stroke="${found ? "#9fd8ff" : "rgba(214,232,255,.4)"}" stroke-width="3" ` +
    `${found ? "" : 'stroke-dasharray="4 6"'} stroke-linecap="round" stroke-linejoin="round"/></svg>` +
    `<div class="tflex tsp tmut" style="font-size:14px">${labels.map((label) => `<span style="width:26px;` +
    `text-align:center">${esc(label)}</span>`).join("")}</div>`);
}

// The Clock card: another city's time, as words and on a little dial
function clockCard(card) {
  const found = card.data;
  const there = found ? new Date(Date.now() + found.offset * 60000) : null;
  const ticks = Array.from({length: 12}, (_, index) => `<path d="M50 9v6" stroke="rgba(255,255,255,.5)" ` +
    `stroke-width="2" transform="rotate(${index * 30} 50 50)"/>`).join("");
  const hands = there ? `<path d="M50 50V28" stroke="#fff" stroke-width="5" stroke-linecap="round" transform="rotate(` +
    `${(there.getHours() % 12 + there.getMinutes() / 60) * 30} 50 50)"/><path d="M50 50V16" stroke="#f2a7d8" ` +
    `stroke-width="3" stroke-linecap="round" transform="rotate(${there.getMinutes() * 6} 50 50)"/>` : "";
  const words = there ? clockWords(there).split(" ") : null;
  const city = card.answers.city || "";
  return typeFrame(card, "small", `<svg class="tabs" style="right:14px;top:17px" width="100" height="100" ` +
    `viewBox="0 0 100 100"><circle cx="50" cy="50" r="46" fill="rgba(255,255,255,.05)" stroke="` +
    `${there ? "#f2a7d8" : "rgba(214,232,255,.45)"}" stroke-width="2.5" ${there ? "" : 'stroke-dasharray="5 5"'}/>` +
    `${ticks}${hands}</svg><div class="tabs tbig" style="left:12px;top:43px;font-size:46px">${words ?
      `${words[0]}<small style="font-size:19px"> ${words[1]}</small>` : slotBlank(130, "– : – –")}</div>` +
    `<div class="tabs tline" style="left:14px;top:101px;right:124px;font-size:17px">${there ? `${esc(found.city)}, ` +
      there.toLocaleDateString("en-US", {weekday: "long"}) : filledOr(city, 110)}</div>`);
}

// The Countdown card: a calendar leaf with the days left, and what it's counting to
function countdownCard(card) {
  const found = card.data;
  const what = (found && found.what) || card.answers.what || "";
  const day = found && found.date ? new Date(`${found.date}T00:00:00`) : null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = day ? Math.round((day - today) / 86400000) : null;
  const words = days === 0 ? "it's today:" : days === 1 ? "day until" : "days until";
  const title = what ? esc(what.charAt(0).toUpperCase() + what.slice(1)) : slotBlank(150);
  return typeFrame(card, "small", `<div class="tabs tleaf${day ? " on" : ""}"><i class="tabs"></i><b class="tabs">` +
    `${day ? days : "–"}</b></div><div class="tabs" style="left:132px;top:46px;right:10px;font-size:18px">` +
    `<span class="tmut">${words}</span><div class="tclip" style="font-size:22px;font-weight:600;margin-top:3px">` +
    `${title}</div>${day ? `<span class="tmut" style="font-size:15px">${day.toLocaleDateString("en-US",
      {weekday: "short", month: "short", day: "numeric"})}</span>` : ""}</div>`);
}

// The Scores card: the game's two teams and scores (yours in bold), and the game's time or state in the corner; on
// a day without a game, the next and the last
function scoresCard(card) {
  const found = card.data;
  const team = String(card.answers.team || "").toLowerCase();

  // A day with no game says when the next is
  if (found && (found.empty || !found.teams.length)) {
    return typeFrame(card, "small", `<div class="tabs tmut" style="right:13px;top:9px;font-size:14px">` +
      `${esc(card.answers.team || "")}</div><div class="tabs" style="left:13px;right:13px;top:38px">` +
      `<div style="font-size:20px;font-weight:600">No game today</div><div class="tclip" style="font-size:16px;` +
      `margin-top:4px">${esc(found.next ? `Next: ${found.next}` : "")}</div><div class="tclip tmut" ` +
      `style="font-size:15px">${esc(found.last || "")}</div></div>`);
  }
  const rows = found ? found.teams.slice(0, 2) : [{}, {}];
  const drawn = rows.map((row, index) => {
    const ours = found && String(row.text || "").toLowerCase().includes(team);
    return `<div class="tflex tsp tteam${found ? " on" : ""}${ours ? " ours" : ""}"><span class="tclip" ` +
      `style="font-size:20px;padding-left:8px">${found ? esc(row.text) : slotBlank(130)}</span><span ` +
      `style="font-size:32px">${found ? esc(row.value) : slotBlank(44)}</span></div>`;
  }).join("");
  const status = found ? `<div class="tabs${found.live ? " tlive" : " tmut"}" style="right:13px;top:9px;` +
    `font-size:14px;font-weight:700">${esc(found.status)}</div>` : "";
  return typeFrame(card, "small", `${status}<div class="tabs" style="left:12px;right:12px;top:37px">${drawn}</div>`);
}

// The List card: the list's name, its first five things (a tap crosses one off in Datebook), and how many are left
function listCard(card) {
  const found = card.data;
  const rows = found ? found.rows.slice(0, 5) : [{}, {}, {}, {}, {}];
  const name = found ? found.name : card.answers.list ? card.answers.list.charAt(0).toUpperCase() +
    card.answers.list.slice(1) : "";
  const drawn = rows.map((row) => {
    const tap = found && crossData(row) ? ` data-tcross="1"${crossData(row)}` : "";
    return `<div class="tlistrow${row.crossed ? " crossed" : ""}${found ? " on" : ""}"${tap}><i>` +
      `${row.crossed ? "✓" : ""}</i><span class="tclip">${found ? esc(row.title) : slotBlank(150)}</span>` +
      `<span class="tmut">${found ? esc(row.value || row.when) : "–"}</span></div>`;
  }).join("") || '<div class="tmut" style="font-size:18px;padding-top:12px">Nothing on this list</div>';
  const left = found ? `<div class="tmut tlistleft">${found.left} left to do</div>` : "";
  const buttons = card.blank ? "" : typeButtons(card);
  return typeFrame(card, "side", `<div style="font-size:28px;font-weight:600;margin:6px 0 6px">` +
    `${name ? esc(name) : slotBlank(210)}</div>${drawn}${left}${buttons}`);
}

// The Package card: when the next delivery comes, from whom (and a note, like needing your signature)
function packageCard(card) {
  const found = card.data;

  // Blank, nothing coming, or the next delivery
  if (!found) {
    return typeFrame(card, "small", `<div class="tabs" style="left:13px;right:13px;top:36px"><div ` +
      `style="font-size:24px">${slotBlank(200)}</div><div style="font-size:16px;margin-top:6px">${slotBlank(150)}` +
      "</div></div>");
  } else if (found.empty) {
    return typeFrame(card, "small", '<div class="tabs tmut" style="left:13px;top:44px;font-size:19px">Nothing ' +
      "coming</div>");
  }
  const who = [found.carrier, found.note].filter(Boolean).join(", ");
  const more = found.more ? `<div class="tabs tmut" style="right:12px;top:9px;font-size:14px">+${found.more} more` +
    "</div>" : "";
  return typeFrame(card, "small", `${more}<div class="tabs" style="left:13px;right:13px;top:36px"><div ` +
    `style="font-size:24px;font-weight:600">${esc(found.when)}</div><div class="tclip${found.note ? " twarn" : ""}" ` +
    `style="font-size:16px;margin-top:3px">${esc(who)}</div><div class="tclip tmut" style="font-size:15px;` +
    `margin-top:2px">${esc(found.title)}</div></div>`);
}

// The Custom card while it asks (once made, it's drawn by the wall's own kit)
function customCard(card) {
  return typeFrame(card, "medium", `<div style="margin-top:12px">${slotBlank(140, "a number",
    "font-size:30px;line-height:52px")}</div><div style="margin-top:10px">${slotBlank(270, "a line of words",
    "font-size:17px;line-height:30px")}</div><div style="margin-top:8px">${slotBlank(270, "another line",
    "font-size:17px;line-height:30px")}</div>`);
}

// The Study timer while it asks: its plain words, with the answers given so far and dashed slots for the rest
function studyCard(card) {
  const answers = card.answers || {};
  const minutes = (value) => value ? `${esc(value)}${/^\d+$/.test(value) ? " min" : ""}` : slotBlank(130);
  return typeFrame(card, "sheet", `<div class="tk" style="margin-top:44px;font-size:30px;font-weight:600">Study for ` +
    `${minutes(answers.focus)} then break for ${minutes(answers.break)}</div><div class="tbig" style="font-size:92px;` +
    `margin:26px 0">${slotBlank(150, "– –")} minutes left</div><div style="font-size:30px">Start at ` +
    `${filledOr(answers.start, 130)}</div><div style="font-size:30px;margin-top:8px">Done at ` +
    `${filledOr(answers.end, 130)}</div>`);
}

// Each type's drawing
const TYPE_DRAW = {timer: timerCard, alarm: alarmCard, buses: busesCard, trains: trainsCard, trip: tripCard,
  weather: weatherCard, clock: clockCard, countdown: countdownCard, scores: scoresCard, list: listCard,
  package: packageCard, custom: customCard, study: studyCard};

// A type card's buttons when it's opened: Close and ★ Save
function typeButtons(card) {
  return `<div class="cbtns tbtns"><button class="ghost" type="button" data-tclose="${esc(card.type)}">Close</button>` +
    `<button class="ghost tsave" type="button" data-tsave="${esc(card.type)}">★ Save</button></div>`;
}

// A type card opened from its slot (as the side card): the timers or alarms each with their own Stop, the buses and
// trains in full, or the card itself; then Close and ★ Save
function typeOpenedHtml(card) {
  const items = (card.data && card.data.items) || [];
  let body = "";

  // Timers and alarms list each one with its Stop; buses list every bus coming; the rest show their card
  if (card.type === "timer" || card.type === "alarm") {
    body = items.map((item) => `<div class="topenrow"><span class="tbig" style="font-size:34px">` +
      `${card.type === "timer" ? clockLeft((Date.parse(item.ends) - Date.now()) / 1000) : `${esc(item.clock)}` +
        `<small style="font-size:16px"> ${esc(item.ampm)}</small>`}</span><span class="tclip" style="flex:1">` +
      `${esc(card.type === "timer" ? item.label : [item.label, item.when].filter(Boolean).join(", "))}</span>` +
      `<button class="ghost tstopbtn" type="button" data-tstop="${esc(item.id)}">Stop</button></div>`).join("");
  } else if (card.type === "buses" && card.data) {
    body = `<div style="font-size:20px;font-weight:600;margin:4px 0 6px">${esc(stopShort(card.data.stop))}</div>` +
      (card.data.buses.map((bus) => `<div class="topenrow">${routeBullet(bus.route, bus.color, true)}<span ` +
        `style="flex:1">${bus.late > 0 ? `<span class="twarn">${bus.late} min late</span>` : bus.live ? "Live" :
          '<span class="tmut">Timetable</span>'}</span><b style="font-size:26px;font-weight:400">` +
        `${minutesTo(bus.due) || "Now"}${minutesTo(bus.due) ? " min" : ""}</b></div>`).join("") ||
        '<div class="tmut">No more buses</div>');
  } else {
    const [width, height] = TYPE_BOXES[TYPE_SIZES[card.type] || "small"];
    const scale = Math.min(1, 294 / width);
    body = `<div class="tholder" style="width:${width * scale}px;height:${height * scale}px"><div style="width:` +
      `${width}px;height:${height}px;transform:scale(${scale});transform-origin:0 0;position:relative">` +
      `${TYPE_DRAW[card.type](card)}</div></div>`;
  }
  return `<div class="glass cardbox tcard tside topened" data-cid="${esc(card.id)}" style="--k:${esc(card.colour)}">` +
    `<span class="tname">${esc(card.name)}</span>${body}${typeButtons(card)}</div>`;
}

// Each type's size (for the opened view and the asking screen)
const TYPE_SIZES = {timer: "small", study: "sheet", alarm: "small", buses: "medium", trains: "medium", trip: "wide",
  weather: "medium", clock: "small", countdown: "small", scores: "small", list: "side", package: "small",
  custom: "medium"};

// A type card as the wall draws it: in its slot, opened big from there, or (the List) as the side card
function typeCardHtml(card, options) {
  return options.size === "side" && card.size !== "side" ? typeOpenedHtml(card) : TYPE_DRAW[card.type](card);
}

// The asking screen: the blank card (with the answers so far) in the middle, John's question, the type's quick picks
// in blue and the question's choices in grey, and Cancel; hidden when nothing asks
function drawAsking() {
  const layer = document.getElementById("asking");
  const shown = live.cards && live.cards.asking;
  layer.classList.toggle("on", Boolean(shown));

  // Nothing asking: empty
  if (!shown) {
    askingDrawn = "";
    layer.innerHTML = "";
    return;
  }
  wokeUntil = Math.max(wokeUntil, Date.now() + WAKE_SECONDS * 1000);  // asking wakes the wall
  const look = JSON.stringify(shown);

  // Only drawn again when it changed
  if (look === askingDrawn) {
    return;
  }
  askingDrawn = look;
  const [width, height] = TYPE_BOXES[shown.size];
  const scale = Math.min(1, ASKING_FIT[0] / width, ASKING_FIT[1] / height);
  const card = {id: `asking-${shown.type}`, type: shown.type, name: shown.name, colour: shown.colour,
    answers: shown.answers, data: null, blank: true};
  const picks = shown.picks.map((pick) => `<button class="tbtn star" type="button" data-tpick="${esc(pick.id)}">★ ` +
    `${esc(pick.name)}</button>`).join("");
  const choices = shown.choices.map((choice) => `<button class="tbtn" type="button" data-tanswer="` +
    `${esc(choice.value)}">${esc(choice.label)}</button>`).join("");
  layer.innerHTML = `<div class="tholder taskcard" style="width:${width * scale}px;height:${height * scale}px">` +
    `<div style="width:${width}px;height:${height}px;transform:scale(${scale});transform-origin:0 0;` +
    `position:relative">${TYPE_DRAW[shown.type](card)}</div></div><div class="taskq">${esc(shown.question)}</div>` +
    `<div class="taskrow">${picks}</div><div class="taskrow">${choices}</div><div class="taskcancel"><button ` +
    'class="tbtn plain" type="button" data-tcancel="1">Cancel</button></div>';
  glow("#asking .taskq");
}

// Keep the wall's cards in step with Nestor's type cards: new ones go up (and glow), changed ones get their new data,
// and ones Nestor closed come down
function syncTypeCards() {
  const up = (live.cards && live.cards.up) || [];
  const ids = up.map((card) => card.id);

  // Cards Nestor closed come down
  for (const item of cardStack.slice()) {
    // Only type cards that aren't up any more
    if (item.card.type && !ids.includes(item.card.id)) {
      cardStack.splice(cardStack.indexOf(item), 1);
    }
  }

  // Each card up: new ones are put up, the rest get their latest data
  for (const card of up) {
    const item = cardStack.find((entry) => entry.card.id === card.id);

    // New (only noted until the wall is drawn: its first drawing puts them up), or updated
    if (!item && !data) {
      cardStack.push({card, closesAt: 0, keepUp: false, at: Date.now()});
    } else if (!item) {
      pushCard(card);
    } else {
      item.card = card;
    }
  }
  const now = JSON.stringify(ids);

  // Only draw again when something changed (and the wall is there to draw on)
  if (now !== typesUp && data) {
    typesUp = now;
    drawCards();
  }
}

// The card section: a tile per type, with its plain name (a held one shows its quick picks to delete)
function typesView() {
  const types = (live.cards && live.cards.types) || [];
  const held = asking && types.find((type) => type.key === asking.id);

  // A held tile: its quick picks, each with Delete
  if (held) {
    const picks = (live.cards.picks[held.key] || []).map((pick) => `<div class="tpickrow"><span>★ ${esc(pick.name)}` +
      `</span><button class="ghost" type="button" data-tpickdel="${esc(pick.id)}">Delete</button></div>`).join("");
    return `<div class="tpicks" style="--k:${esc(held.colour)}"><b class="tk">${esc(held.name)} quick picks</b>` +
      `${picks || '<div class="tmut">None yet: tap ★ Save on a filled card</div>'}<div class="tmut" style="font-size:` +
      `14px">To rename one, tell John</div><button class="ghost" type="button" data-ckeepcard="1">Done</button></div>`;
  }
  return '<div class="ttiles">' + types.map((type) => `<div class="ttile" data-ttile="${esc(type.key)}" ` +
    `style="--k:${esc(type.colour)}"><svg viewBox="0 0 24 24">${TYPE_ICONS[type.key]}</svg>${esc(type.name)}</div>`)
    .join("") + "</div>";
}

// Ask Nestor to do a card type's tap; a failed one says so
async function typeAct(action, fields) {
  // A failed call says so rather than nothing
  try {
    const reply = await fetch("/wall/act", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.assign({action}, fields)), signal: AbortSignal.timeout(15000)});
    const done = await reply.json();

    // A tap Nestor refused says why
    if (done.error) {
      showToast(done.error);
    }
    return done;
  } catch (error) {
    showToast("Nestor didn't answer; try again");
    return {};
  }
}

// A tap on a card type's part of the wall (the asking screen, a type card's buttons, the card section's tiles and
// quick picks); returns true when it was one
function typeTap(event) {
  const answer = event.target.closest("[data-tanswer]");
  const pick = event.target.closest("[data-tpick]");
  const cancel = event.target.closest("[data-tcancel]");
  const close = event.target.closest("[data-tclose]");
  const save = event.target.closest("[data-tsave]");
  const stop = event.target.closest("[data-tstop]");
  const cross = event.target.closest("[data-tcross]");
  const tile = event.target.closest("[data-ttile]");
  const pickDelete = event.target.closest("[data-tpickdel]");

  // Each kind of tap its own way
  if (answer) {
    typeAct("type_answer", {value: answer.dataset.tanswer});
  } else if (pick) {
    typeAct("type_pick", {id: pick.dataset.tpick});
  } else if (cancel) {
    typeAct("type_cancel", {});
  } else if (close) {
    opened = null;
    typeAct("type_close", {type: close.dataset.tclose});
  } else if (save) {
    typeAct("type_save", {type: save.dataset.tsave}).then((done) => done.name && showToast(`Saved ★ ${done.name}`));
  } else if (stop) {
    typeAct("type_stop", {id: stop.dataset.tstop});
  } else if (cross) {
    crossItem(cross);
  } else if (tile && big.open === "cards" && !skipClick) {
    closeBig();
    typeAct("type_tile", {type: tile.dataset.ttile});
  } else if (pickDelete) {
    typeAct("type_pick_delete", {id: pickDelete.dataset.tpickdel}).then(() => renderBig());
  } else {
    return false;
  }
  return true;
}

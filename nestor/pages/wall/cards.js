// The wall's cards: the big clock and the weather line with the timer chips, the Next card (or "Nothing else today",
// or the ringing card with Stop and Snooze), the rail with Later today, the trains, men's foil and now playing, and
// the night clock in the sleeping period. Filled from Nestor's /wall/state every 20 seconds and its live feed.
const REFRESH_SECONDS = 20;
const WAKE_SECONDS = 30;  // Touching the night clock shows the full wall this long
const TOAST_SECONDS = 2.6;
const NIGHT_COLOUR = "255, 176, 90";  // dim amber
const NIGHT_BRIGHT = 0.22;
let data = null;
let fetchedAt = 0;
let live = {john: "idle", muted: false, ringing: null, sleeping: false, alarm: null, timers: [], commands: [],
  tweaks: {flipped: false, hidden: {}, off_until: "", dim_until: "", awake_until: "", station: ""}};
let wokeUntil = 0;
let toastUntil = 0;
const BIG_SECONDS = 30;  // A bigger screen closes by itself after this long
const BIG_TITLES = {cards: "Cards", days: "Your week", weather: "Weather · next 12 hours",
  fencing: "Men's foil this week",
  trip: "Your trip", lists: "Lists", trains: "Trains", playing: "Now playing", journey: "Planned by John",
  tripcard: "Trip"};
const BIG_VIEWS = {week: "days", weather: "weather", fencing: "fencing", trip: "trip", lists: "lists",
  trains: "trains", playing: "playing", journey: "journey"};  // John's names for the screens
const JOURNEY_SECONDS = 60;  // John's journey stays open longer, and on while he's talking
const FLIPS = {days: ["lists", "Lists ›"], lists: ["days", "‹ Week"]};  // Your week and Lists switch with one button
// The bigger screen: which is open and when it closes; list: the Lists column opened; train: the stops shown; weekAhead:
// next week on the Week screen; tripId: the trip whose card is open; tripBack: opened from the Trips list ("‹ Trips")
const big = {open: null, closesAt: 0, list: "", train: "", weekAhead: false, tripId: "", tripBack: false};
let autoOpened = "";  // The Next card whose trip screen opened by itself at leave time
let bigSeen = null;  // The last bigger-screen request from John that was acted on
let commandSeen = null;  // The last command from John that was acted on
let reported = "";  // What the wall last told Nestor it shows
let reportedAt = 0;
const REPORT_SECONDS = 60;  // The wall tells Nestor what it shows at least this often
const GLOW_MS = 1600;  // How long what John changed glows

// John's cards up on the wall, oldest first: {card (as Nestor sends it), closesAt (0: no time), keepUp}. Side cards
// and sheets stack (the newest on top, "+1" for the rest); small, medium and wide cards sit in their slots and take
// turns when they share one. The kit (cardkit.js) draws them.
const cardStack = [];
const FACT_MS = 30000;  // a fact card closes after this long
const LAST_HOUR_MS = 3600000;  // a countdown stays up in its last hour
const TURN_MS = 10000;  // cards sharing a slot take turns this often
const OPEN_MS = 30000;  // a slot card opened big by a tap goes back to its slot after this long
const RAIL_SLOTS = ["top_right", "trains", "bottom_right"];  // slots the rail makes room for
const RAIL_HEIGHT = 460;  // the rail's height, and the gap between its cards (px)
const RAIL_GAP = 10;
const LATER_LEAST = 64;  // Later today goes when it has less room than this (a line or two)
const turns = {};  // when each slot's turns started and which card went first: {trains: {start, first}}
let opened = null;  // a slot card opened big by a tap: {id, until}
const drawnPlaces = {};  // each place's card as last drawn, so an unchanged one isn't drawn again
let railRoom = "{}";  // the room the rail last made for slot cards
const HOLD_MS = 500;  // holding a tile on the Cards screen this long asks to delete its card
const HOLD_WOBBLE = 12;  // a finger may move this far (px) and still be holding
const ASK_MS = 8000;  // the tile goes back to normal if nobody answers in this long
let held = null;  // a tile being held: {id, tile, x, y, timer}
let asking = null;  // the card whose tile asks "Delete ___?": {id, until}
let skipClick = false;  // the tap that ends a hold doesn't open the card

// How long from now a card stays up: 30 seconds for a fact (or a live card that's over, a countdown more than an hour
// off, a timer that isn't running), else until it ends (0)
function cardCloses(card) {
  const now = Date.now();
  const countdown = card.pieces.find((piece) => piece.type === "countdown");
  const timer = card.pieces.find((piece) => piece.type === "timer");

  // Live cards, countdowns in their last hour and running timers stay
  if (card.stays === "live") {
    return 0;
  } else if (card.stays === "countdown" && countdown && new Date(countdown.to).getTime() - now < LAST_HOUR_MS) {
    return 0;
  } else if (card.stays === "timer" && timer && runningTimer(timer, live.timers)) {
    return 0;
  }
  return now + FACT_MS;
}

// Where a card goes: its slot for small, medium and wide cards, else the big stack (the side card or the sheet)
function placeOf(card) {
  return COMPACT_SIZES.includes(card.size) ? card.slot : "big";
}

// Put a card up (moving it to the top if it's up already) and glow it; a slot card shows at once, then takes turns
function pushCard(card) {
  const index = cardStack.findIndex((item) => item.card.id === card.id);
  const keepUp = index >= 0 && cardStack[index].keepUp;

  // An open card moves to the top
  if (index >= 0) {
    cardStack.splice(index, 1);
  }
  cardStack.push({card, closesAt: cardCloses(card), keepUp, at: Date.now()});

  // A slot card goes first in its slot
  if (placeOf(card) !== "big") {
    turns[card.slot] = {start: Date.now(), first: card.id};
  }
  drawCards();
  glow(`#cardlayer [data-cid="${card.id}"]`);
}

// Take a card off the wall by its place in the stack
function dropCard(index) {
  // Only a card that's up
  if (index >= 0) {
    cardStack.splice(index, 1);
    drawCards();
  }
}

// Close a card by its name (the top one when no name is given)
function closeCard(name) {
  const wanted = String(name || "").toLowerCase();
  dropCard(wanted ? cardStack.findIndex((item) => item.card.name.toLowerCase().includes(wanted)) :
    cardStack.length - 1);
}

// Keep a card up until it's closed or bedtime (by its name, or the top one)
function keepCard(name) {
  const wanted = String(name || "").toLowerCase();
  const item = wanted ? cardStack.find((entry) => entry.card.name.toLowerCase().includes(wanted)) :
    cardStack[cardStack.length - 1];

  // Only a card that's up
  if (item) {
    item.keepUp = true;
    drawCards();
    glow(`#cardlayer [data-cid="${item.card.id}"]`);
  }
}

// Fresh values for the cards that are up, from the latest wall state
function syncCards() {
  // Each card up gets its latest data (a deleted one closes; type cards keep up from the live feed)
  for (const item of cardStack.slice()) {
    const fresh = (data.cards || []).find((card) => card.id === item.card.id);

    // A type card, gone from Nestor, or updated
    if (item.card.type) {
      continue;
    } else if (!fresh) {
      cardStack.splice(cardStack.indexOf(item), 1);
    } else {
      item.card = fresh;
    }
  }
  drawCards();
}

// The card a slot shows now, and which of how many it is (they take turns every 10 seconds); null when it's empty
function slotTurn(slot) {
  const items = cardsUp().filter((item) => placeOf(item.card) === slot);
  const turn = turns[slot] || {start: 0, first: ""};

  // Nothing in the slot
  if (!items.length) {
    return null;
  }
  const first = Math.max(0, items.findIndex((item) => item.card.id === turn.first));
  const index = (first + Math.floor((Date.now() - turn.start) / TURN_MS)) % items.length;
  return {item: items[index], index, count: items.length};
}

// Return true if a slot must stay clear now: nothing covers the Next card while something rings or it's time to go
function slotHidden(slot) {
  return slot === "next" && Boolean(live.ringing || (data && data.next && data.next.urgent));
}

// The room each rail slot's cards need (the tallest card there), so the rail makes space for them; when they can't
// all fit, bottom_right and then top_right get none (their cards wait) and the trains slot keeps its room
function railSpace() {
  const room = {};

  // Each card in a rail slot
  for (const item of cardStack) {
    const slot = placeOf(item.card);

    // Only the rail's slots
    if (RAIL_SLOTS.includes(slot)) {
      room[slot] = Math.max(room[slot] || 0, SIZE_BOXES[item.card.size][1]);
    }
  }

  // Too much for the rail: the last slots give up their room
  for (const slot of ["bottom_right", "top_right"]) {
    const needed = Object.values(room).reduce((total, height) => total + height + RAIL_GAP, -RAIL_GAP);

    // Only while it doesn't fit
    if (needed > RAIL_HEIGHT) {
      delete room[slot];
    }
  }
  return room;
}

// Keep the rail on the screen when slot cards take room: music, then men's foil step aside, and Later today goes when
// it's too squeezed to read
function fitRail() {
  const rail = document.getElementById("rail");
  const later = rail.querySelector('[data-open="days"]');
  const needed = () => [...rail.children].filter((child) => child !== later && child.style.display !== "none")
    .reduce((total, child) => total + Math.max(child.getBoundingClientRect().height / screenScale, child.scrollHeight) +
      RAIL_GAP,
      later ? LATER_LEAST : -RAIL_GAP);  // the cards' own heights (squeezed or not) and Later today's least

  // One at a time while it doesn't fit
  for (const name of ["playing", "fencing"]) {
    const card = rail.querySelector(`[data-open="${name}"]`);

    // Only while it's too full
    if (card && needed() > RAIL_HEIGHT) {
      card.style.display = "none";
    }
  }

  // Later today needs room for a line or two
  if (later && later.getBoundingClientRect().height / screenScale < LATER_LEAST) {
    later.style.display = "none";
  }
}

// Where a slot is on the screen now ([left, top, width, height]), or null when it has no spot: rail slots sit in the
// room the rail made, top_left under the clock and weather (clear of the Next card), next over the Next card
function slotBox(slot, size) {
  const [width, height] = SIZE_BOXES[size];
  const screen = document.getElementById("screen").getBoundingClientRect();
  const leftCard = document.querySelector("#leftcol > :last-child");

  // Each kind of slot its own way (a rail slot without room, below the rail's end, waits)
  if (RAIL_SLOTS.includes(slot)) {
    const space = document.querySelector(`#rail [data-slot="${slot}"]`);
    const box = space && space.getBoundingClientRect();
    const railBottom = document.getElementById("rail").getBoundingClientRect().bottom;
    const fits = box && box.top + height * screenScale <= railBottom + 1;
    return fits ? [(box.left - screen.left) / screenScale, (box.top - screen.top) / screenScale, box.width / screenScale,
      height] : null;
  } else if (slot === "top_left" && leftCard) {
    const clock = document.getElementById("clockblock").getBoundingClientRect();
    const nextTop = leftCard.getBoundingClientRect().top;
    const top = Math.min(clock.bottom + 8 * screenScale, nextTop - (8 + height) * screenScale);
    return [(clock.left - screen.left) / screenScale, (top - screen.top) / screenScale, width, height];
  } else if (slot === "next" && leftCard && !slotHidden(slot)) {
    const box = leftCard.getBoundingClientRect();
    return [(box.left - screen.left) / screenScale, (box.bottom - screen.top) / screenScale - height,
      box.width / screenScale, height];
  }
  return null;
}

// Put each slot card on its spot (hidden while its slot has none); the Next card hides under a wide card over it
function placeCards() {
  const leftCard = document.querySelector("#leftcol > :last-child");
  let covered = false;

  // Each slot's holder
  document.querySelectorAll("#cardlayer .cardholder[data-size]").forEach((holder) => {
    const box = slotBox(holder.dataset.place, holder.dataset.size);
    holder.style.display = box ? "" : "none";
    covered = covered || (Boolean(box) && holder.dataset.place === "next");

    // Only a slot with a spot
    if (box) {
      holder.style.left = `${box[0]}px`;
      holder.style.top = `${box[1]}px`;
      holder.style.width = `${box[2]}px`;
      holder.style.height = `${box[3]}px`;
    }
  });

  // The Next card shows again once nothing covers it
  if (leftCard) {
    leftCard.style.visibility = covered ? "hidden" : "";
  }
}

// The cards that may show now: every card that's up, but over John's office or his gaming loft only the ones put up
// since it opened
function cardsUp() {
  const since = officeShowing() ? office.openedAt : gamingShowing() ? gaming.openedAt : 0;
  return cardStack.filter((item) => item.at >= since);
}

// What to draw now: the big stack's top card (with how many wait under it), each slot's card on its turn, and a slot
// card opened big by a tap; [place, item, options] each
function cardsToDraw() {
  const wanted = [];
  const up = cardsUp();
  const big = up.filter((item) => placeOf(item.card) === "big");

  // Each slot that has cards
  for (const slot of new Set(up.map((item) => placeOf(item.card)))) {
    const turn = slot === "big" ? null : slotTurn(slot);

    // Slot cards take turns
    if (turn) {
      wanted.push([slot, turn.item, {turn: [turn.index, turn.count]}]);
    }
  }

  // The big stack shows its top card
  if (big.length) {
    wanted.push(["big", big[big.length - 1], {under: big.length - 1}]);
  }
  const shown = opened && up.find((item) => item.card.id === opened.id);

  // A slot card opened big shows as the side card, until its time is up
  if (shown && Date.now() < opened.until) {
    wanted.push(["opened", shown, {size: "side"}]);
  } else {
    opened = null;
  }
  return wanted;
}

// Draw the cards that are up (each place only when it changed or has a clock ticking), make room in the rail for
// slot cards, and put them on their spots; the hare keeps out from under a card below the clock
function drawCards() {
  const layer = document.getElementById("cardlayer");
  const wanted = cardsToDraw();
  const places = wanted.map((entry) => entry[0]);

  // Places with nothing left go
  for (const holder of layer.querySelectorAll(".cardholder")) {
    // Only places not drawn any more
    if (!places.includes(holder.dataset.place)) {
      holder.remove();
      delete drawnPlaces[holder.dataset.place];
    }
  }

  // Each place's card
  for (const [place, item, options] of wanted) {
    const look = JSON.stringify([item.card, options, item.keepUp]);
    let holder = layer.querySelector(`.cardholder[data-place="${place}"]`);

    // A new place gets its holder (slot cards are placed on their spot; the side card and sheet place themselves)
    if (!holder) {
      holder = document.createElement("div");
      holder.dataset.place = place;
      holder.className = `cardholder${place === "big" || place === "opened" ? " full" : ""}` +
        `${place === "opened" ? " opened" : ""}`;
      layer.appendChild(holder);
    }

    // A card that hasn't changed (and has nothing ticking) stays as drawn; one that has keeps its custom code running
    if (look !== drawnPlaces[place] || cardMoves(item.card)) {
      drawnPlaces[place] = look;
      drawCard(holder, cardHtml(item.card, Object.assign({keepUp: item.keepUp, timers: live.timers}, options)),
        item.card);
    }

    // Slot cards are measured by their size
    if (place !== "big" && place !== "opened") {
      holder.dataset.size = item.card.size;
    }
  }
  wall.leftCard = places.includes("top_left");
  const room = JSON.stringify(railSpace());

  // A change in the rail's room redraws the rail (which places the cards); otherwise just place them
  if (room !== railRoom && data) {
    railRoom = room;
    renderCards();
  } else {
    placeCards();
  }
}

// Close cards whose time is up (kept-up ones close at bedtime), then draw again (clocks move on, slots take turns)
function tickCards() {
  const now = Date.now();

  // Each card: past its time, or kept up into the night
  for (const item of cardStack.slice()) {
    const over = !item.keepUp && item.closesAt && now > item.closesAt;

    // Gone when its time is up
    if (over || (item.keepUp && live.sleeping)) {
      cardStack.splice(cardStack.indexOf(item), 1);
    } else if (!item.closesAt && !item.keepUp) {
      item.closesAt = cardCloses(item.card);  // a live card that ended starts its 30 seconds
    }
  }

  // Only when something's up (or just went)
  if (cardStack.length || document.querySelector("#cardlayer .cardholder")) {
    drawCards();
  }
}

// A card button tapped (on the Custom card or an old card): Close, Keep up, Favourite (Nestor keeps it), or a timer's
// Start, Stop or Reset
async function cardButton(kind, value, id) {
  const index = cardStack.findIndex((item) => item.card.id === id);

  // Close and Keep up happen here; the rest ask Nestor
  if (index < 0) {
    return;
  } else if (kind === "close") {
    dropCard(index);
    return;
  } else if (kind === "keep") {
    cardStack[index].keepUp = true;
    drawCards();
    return;
  }
  const action = kind === "fav" ? "card_fav" : "card_timer";

  // A failed call says so rather than nothing
  try {
    await fetch("/wall/act", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action, id, button: value}), signal: AbortSignal.timeout(10000)});
    await refresh();
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// Open a slot card big (as the side card, with Close, Keep up and Favourite) for 30 seconds; a tap on it puts it back
function openSlotCard(id) {
  opened = opened && opened.id === id ? null : {id, until: Date.now() + OPEN_MS};
  drawCards();
}

// Start holding a tile in the card section: its edge glows; held half a second, it shows the type's quick picks
function holdStart(event) {
  const tile = event.target.closest("[data-ttile]");
  skipClick = false;

  // Only a tile on the Cards screen (not its own buttons, and not one already asking)
  if (big.open !== "cards" || !tile || tile.classList.contains("asking") || event.target.closest("button")) {
    return;
  }
  holdCancel();
  tile.classList.add("holding");
  held = {id: tile.dataset.ttile, tile, x: event.clientX, y: event.clientY, timer: setTimeout(holdDone, HOLD_MS)};
}

// A finger that moves away from the tile is no hold
function holdMove(event) {
  // Only while holding, past a little wobble
  if (held && Math.hypot(event.clientX - held.x, event.clientY - held.y) > HOLD_WOBBLE) {
    holdCancel();
  }
}

// Let go before the time: back to the usual tile (a short tap still opens the card)
function holdCancel() {
  // Only while holding
  if (held) {
    clearTimeout(held.timer);
    held.tile.classList.remove("holding");
    held = null;
  }
}

// Held long enough: the type's quick picks show (for a while), and the tap that ends the hold doesn't ask for the card
function holdDone() {
  asking = {id: held.id, until: Date.now() + ASK_MS * 3};
  held = null;
  skipClick = true;
  big.closesAt = Math.max(big.closesAt, Date.now() + BIG_SECONDS * 1000);  // the screen stays while it asks
  renderBig();
}



// Where the rail's cards, the clock and the Next card are now (for Claude Desktop's previews of slot cards)
function wallLayout() {
  const screen = document.getElementById("screen").getBoundingClientRect();
  const box = (element) => {
    const found = element.getBoundingClientRect();
    return [Math.round((found.left - screen.left) / screenScale), Math.round((found.top - screen.top) / screenScale),
      Math.round(found.width / screenScale), Math.round(found.height / screenScale)];
  };
  const rail = [...document.querySelectorAll("#rail > *")].filter((element) => element.style.display !== "none")
    .map((element) => [element.dataset.open || `slot:${element.dataset.slot}`].concat(box(element)));
  const clock = document.getElementById("clockblock");
  const leftCard = document.querySelector("#leftcol > :last-child");
  return {rail, clock: clock ? box(clock) : null, next: leftCard ? box(leftCard) : null};
}
const OFFLINE_AFTER = 2;  // Updates missed in a row before the wall shows it's reconnecting
let missed = 0;
let offline = false;

// A small train or plane picture for the Next card's status line
function statusIcon(kind) {
  // A plane for flights, a train front otherwise
  if (kind === "flight") {
    return '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">' +
      '<path d="M2 13l9-2V5a1.5 1.5 0 0 1 3 0v6l8 2v2l-8-1v4l2 1.5V21l-3.5-1L9 21v-1.5L11 18v-4l-9 1z" ' +
      'fill="currentColor"/></svg>';
  }
  return '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">' +
    '<rect x="5" y="3" width="14" height="14" rx="3" fill="none" stroke="currentColor" stroke-width="2"/>' +
    '<path d="M5 10h14M9 21l-2 0 2-4M15 21l2 0-2-4" ' +
    'stroke="currentColor" stroke-width="2" fill="none"/><circle cx="9" cy="13.5" r="1.2" fill="currentColor"/>' +
    '<circle cx="15" cy="13.5" r="1.2" fill="currentColor"/></svg>';
}

// The weather line by the clock: temperature and words, "Rain from 4 PM" when rain is coming, and "as of 2:10 PM" when
// the forecast is an old one; "Weather couldn't load" when there's none to show
function weatherLine() {
  const weather = data && data.weather;

  // Weather that couldn't be loaded says so; none yet (or no home location) leaves the line out
  if (data && data.weather_problem && (!weather || weather.temp === null)) {
    return '<div class="row tapme" data-open="weather" style="margin-top:8px">' +
      '<span class="rainnote warn">Weather couldn\'t load</span></div>';
  } else if (!weather || weather.temp === null) {
    return "";
  }
  const rain = weather.rain_from ? `<span class="rainnote">· ${esc(weather.rain_from)}</span>` : "";
  const old = weather.as_of ? `<span class="rainnote warn">· as of ${esc(weather.as_of)}</span>` : "";
  return `<div class="row tapme" data-open="weather" style="margin-top:8px">` +
    `<span style="font-size:26px;font-weight:600">${esc(weather.temp)}°</span>` +
    `<span style="font-size:15px">${esc(weather.words)}</span>${rain}${old}</div>`;
}

// The Next card: the start time big on the left with the countdown, the details on the right; orange when it's time
// to go
function nextCard(next) {
  // One line per status: a flight's, then its train's
  const status = (next.statuses || []).map((line) => `<div class="nstatus${line.late ? " late" : ""}">` +
    `${statusIcon(line.kind)}<span>${esc(line.text)}</span></div>`).join("");
  const place = next.place ? `<div>${esc(next.place)}</div>` : "";
  const leave = next.leave ? `<div class="nleave">${esc(next.leave)}</div>` : "";
  const bring = next.bring ? `<div>Bring: ${esc(next.bring)}</div>` : "";
  const opens = next.trip_id ? `data-tripopen="${esc(next.trip_id)}"` : 'data-open="trip"';

  // A flight or a train ride shows as a ticket
  if (next.ticket) {
    return ticketCard(next, opens);
  }
  const chip = next.chip ? `<div class="tchip">${esc(next.chip)}</div>` : "";
  return `<div class="gelcard${next.urgent ? " urgent" : ""} nextsplit tapme" ${opens}><div class="nbig">` +
    '<div class="ntime">' +
    `${esc(next.time)}<small>${esc(next.ampm)}</small></div><div class="nsoon">${esc(next.soon)}</div></div>` +
    `<div class="ndetail">${chip}<div class="ntitle">${esc(next.title)}</div>${place}${leave}${bring}${status}</div>` +
    "</div>";
}

// The Next card as a ticket (a flight or a train ride): the trip's chip and the countdown, from and to big with their
// times, the leave line, and the flight's and train's pills side by side; one line each, so nothing wraps or is cut
function ticketCard(next, opens) {
  const ticket = next.ticket;
  const pills = ticket.pills.map((pill) => `<span class="nstatus${pill.late ? " late" : ""}">` +
    `${statusIcon(ticket.kind === "flight" && pill === ticket.pills[0] ? "flight" : "train")}` +
    `<span>${esc(pill.text)}</span></span>`).join("");
  const chip = next.chip ? `<span class="tchip">${esc(next.chip)}</span>` : `<span class="tchip">` +
    `${esc(next.title)}</span>`;
  return `<div class="gelcard${next.urgent ? " urgent" : ""} ticket tapme" ${opens}><div class="ttop">${chip}` +
    `<span class="grow"></span><span class="nsoon">${esc(next.soon)}</span></div><div class="tends">` +
    `<div><div class="tcode">${esc(ticket.from)}</div><div>${esc(ticket.departs)}</div></div>` +
    `<div class="tline">${statusIcon(ticket.kind === "flight" ? "flight" : "train")}</div>` +
    `<div style="text-align:right"><div class="tcode">${esc(ticket.to)}</div><div>${esc(ticket.lands)}</div></div>` +
    `</div>${next.leave ? `<div class="nleave">${esc(next.leave)}</div>` : ""}<div class="tpills">${pills}</div></div>`;
}

// The free-time card that takes the Next card's place when nothing else is on today
function freeCard() {
  const evening = new Date().getHours() >= 16;
  return `<div class="gelcard freecard"><div class="freetitle">Nothing else today</div>` +
    `<div class="freesub">${evening ? "Enjoy the evening." : "Enjoy your day."}</div></div>`;
}

// Later today's rows (only what's still to come, without second lines, as the bigger text needs)
function laterRows() {
  const rows = data.later || [];

  // Nothing left: say so
  if (!rows.length) {
    return '<div class="small muted" style="padding:4px 6px">All done for today</div>';
  }
  return rows.map((row) => `<div class="ev"><div class="t">${esc(row.time)}</div><div class="n">` +
    `<span>${esc(row.title)}</span>${row.tag ? `<span class="chip">${esc(row.tag)}</span>` : ""}</div></div>`).join("");
}

// The train board: the one that just left faded, the next ones with track and status (late in orange, cancelled in red
// and struck through), or a line when there are no more tonight
function trainCard() {
  const board = data.trains;
  const title = board.title.replace(/ Penn Station| Station/g, "");

  const label = `<span class="label">Trains · ${esc(title)}</span><span class="flipon" data-flipon="1">⇄</span>`;

  // An empty board means the trains are done for the night
  if (!board.rows.length) {
    return `<div class="glass pad tapme" data-open="trains">${label}<div class="notrains">No more trains tonight` +
      "</div></div>";
  }
  const rows = board.rows.map((train) => {
    const row = {gone: " gone", cancelled: " cancelled"}[train.state] || "";
    const colour = {late: "warn", cancelled: "bad"}[train.state] || (train.track === "Tr —" ? "muted" : "");
    return `<div class="train${row}"><span class="tt">${esc(train.time)}</span><span class="muted">` +
      `${esc(train.track)}</span><span class="${colour}">${esc(train.status)}</span></div>`;
  }).join("");
  return `<div class="glass pad tapme" data-open="trains">${label}<div style="margin-top:3px">${rows}</div></div>`;
}

// The men's foil card: this week's schedule, with LIVE for an event on now (no Watch or Results buttons)
function foilCard() {
  const rows = data.foil.map((event) => `<div class="frow"><span class="fday${event.live ? " live" : ""}">` +
    `${esc(event.day)}</span><span class="grow fname"><b>${esc(event.name)}</b>` +
    `<span class="muted"> · ${esc(event.where)}</span></span>` +
    `<span class="muted">${esc(event.time)}</span></div>`).join("");
  return `<div class="glass pad tapme" data-open="fencing"><span class="label">Men's foil</span>` +
    `<div style="margin-top:3px">${rows}</div></div>`;
}

// The now-playing card: album art, song, artist and album, and how far it's got (show only, no controls)
function musicCard() {
  const music = data.music;
  const art = music.art ? ` style="background-image:url('${esc(music.art)}')"` : "";
  return `<div class="glass pad row tapme" data-open="playing"><div class="art"${art}></div><div class="grow">` +
    '<div class="small" ' +
    `style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(music.track)}</div>` +
    `<div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">` +
    `${esc(music.artists.join(", "))}${music.album ? ` · ${esc(music.album)}` : ""}</div>` +
    `<div class="bar" style="margin-top:5px"><i id="musicBar"></i></div></div></div>`;
}

// A countdown's time left as 4:32 (or 1:04:32 past an hour)
function clockLeft(seconds) {
  const whole = Math.max(0, Math.ceil(seconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole % 3600 / 60);
  const rest = String(whole % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

// The ringing card over the left side: what's ringing, with Stop and Snooze side by side (a study session's switch
// has Stop only: its next switch keeps its time)
function ringCard() {
  const snooze = live.ringing.kind === "study" ? "" :
    '<button class="ghost snooze" type="button" data-ring="snooze">Snooze 9 min</button>';
  return `<div class="gelcard urgent ringcard"><div class="label" style="background:rgba(80,30,0,0.35)">` +
    `${esc(live.ringing.sub)}</div><div class="rtitle">${esc(live.ringing.title)}</div><div class="rbtns">` +
    '<button class="gel bigstop" type="button" data-ring="stop">Stop</button>' + snooze + '</div></div>';
}

// Show a short message at the bottom of the screen after a tap
function showToast(message) {
  const toast = document.getElementById("wallToast");
  toast.textContent = message;
  toast.classList.add("show");
  toastUntil = Date.now() + TOAST_SECONDS * 1000;
}

// Is the night clock showing: in the sleeping period, unless a touch woke the wall for a while or a bigger screen is
// open (it comes back once that closes)
function nightShowing() {
  return live.sleeping && Date.now() > wokeUntil && !big.open && !untilNow(live.tweaks.awake_until);
}

// Return true if a tweak's time ("2026-11-30T23:00:00") is still to come
function untilNow(iso) {
  return Boolean(iso) && Date.now() < new Date(iso).getTime();
}

// Return true if John turned the screen off and no tap has woken it
function isOff() {
  return untilNow(live.tweaks.off_until) && Date.now() > wokeUntil;
}

// The screen off (black until its time; a tap shows the wall for 30 seconds) and dimmed
function drawTweaks() {
  const off = isOff();
  document.getElementById("offscreen").classList.toggle("on", off);
  document.getElementById("dimmer").classList.toggle("on", untilNow(live.tweaks.dim_until));
  wall.night = wall.night || off;  // the scene rests while the screen is off
}

// Make what John changed glow aqua for a moment
function glow(selector) {
  const element = document.querySelector(selector);

  // Nothing to glow when it isn't there
  if (!element) {
    return;
  }
  element.classList.remove("johnglow");
  void element.offsetWidth;  // starts the glow again
  element.classList.add("johnglow");
  setTimeout(() => element.classList.remove("johnglow"), GLOW_MS);
}

// The night clock: black, with the time and the first alarm in dim amber (brighter while something rings, with its
// card in the corner)
function drawNight() {
  const night = document.getElementById("night");
  const showing = nightShowing();
  const now = new Date();
  night.classList.toggle("on", showing);
  wall.night = showing;

  // Nothing to draw while it's hidden
  if (!showing) {
    return;
  }
  const bright = live.ringing ? Math.max(NIGHT_BRIGHT, 0.5) : NIGHT_BRIGHT;
  const alarm = live.alarm ? `<div class="nline">Alarm ${esc(live.alarm)}</div>` : "";
  night.innerHTML = `<div class="nclock" style="color:rgba(${NIGHT_COLOUR}, ${bright})">` +
    `${now.getHours() % 12 || 12}:${String(now.getMinutes()).padStart(2, "0")}` +
    `<small>${now.getHours() < 12 ? "AM" : "PM"}</small>${alarm}</div>` +
    (live.ringing ? `<div class="nring">${ringCard()}</div>` : "");
}

// The Mic button beside Cards: "Mic" while John can hear, red "Mic off" while he's muted
function micChip() {
  const icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="2.5" width="6" height="12" rx="3"></rect>' +
    '<path d="M5.5 11a6.5 6.5 0 0 0 13 0"></path><path d="M12 17.5V21"></path>' +
    (live.muted ? '<path d="M3.5 3.5l17 17"></path>' : "") + "</svg>";
  return `<span class="cardchip tapme micchip${live.muted ? " muted" : ""}" data-mic="1">${icon}` +
    `${live.muted ? "Mic off" : "Mic"}</span>`;
}

// Mute or unmute John's microphone from the Mic button (the live feed then redraws it); muting while he's in a
// conversation stops him too
async function flipMic() {
  const muted = !live.muted;

  // A failed call says so rather than nothing
  try {
    const reply = await fetch("/john/mute", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({muted}), signal: AbortSignal.timeout(10000)});
    showToast(!reply.ok ? "Nestor didn't answer; try again" : muted ? "John can't hear you now" :
      "John's listening again");  // Nestor ends a conversation going on itself
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// Draw the clock area, the Next card and the rail from the latest data
function renderCards() {
  const header = data.updated ? `<span class="hcount stalehead">${esc(data.updated)}</span>` :
    data.counts ? `<span class="hcount tapme" data-open="lists">${esc(data.counts)}</span>` : "";
  const below = (data.foil.length ? 1 : 0) + (data.music ? 1 : 0);
  const clock = '<div class="shadow" id="clockblock"><div class="row" style="align-items:flex-end;gap:10px">' +
    '<span id="clock" style="font-size:112px;font-weight:300;line-height:0.85;letter-spacing:-2px"></span>' +
    '<span id="ampm" style="font-size:24px;padding-bottom:8px"></span></div>' +
    `<div id="date" style="font-size:21px;margin-top:8px"></div>${weatherLine()}` +
    (offline ? '<div class="offbadge">Reconnecting to Nestor…</div>' : "") +
    '<span class="cardchip tapme" data-cardsopen="1">▦ Cards</span>' + micChip() + '</div>';
  const later = `<div class="glass pad stack tapme${below > 1 ? " tight" : ""}" data-open="days" ` +
    'style="flex:1;gap:2px;min-height:0;overflow:hidden">' +
    `<div class="row"><span class="label">Later today</span>${header}</div>${laterRows()}</div>`;
  const hidden = live.tweaks.hidden || {};  // rail cards John hid for the day
  const room = railSpace();  // what slot cards need in the rail: {slot: height}
  const space = (slot) => room[slot] ? `<div class="slotspace" data-slot="${slot}" style="height:${room[slot]}px">` +
    "</div>" : "";
  const trains = room.trains ? space("trains") : data.trains && !hidden.trains ? trainCard() : "";
  const rail = space("top_right") + (hidden.later ? "" : later) + trains +
    (data.foil.length && !hidden.foil ? foilCard() : "") + (data.music && !hidden.music ? musicCard() : "") +
    space("bottom_right");
  railRoom = JSON.stringify(room);
  document.getElementById("cards").classList.toggle("offline", offline);
  document.getElementById("cards").innerHTML = '<div style="position:absolute;inset:10px;display:grid;' +
    'grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:10px">' +
    `<div class="stack" id="leftcol" style="justify-content:space-between;padding:6px 6px 0">${clock}` +
    `${live.ringing ? ringCard() : data.next ? nextCard(data.next) : freeCard()}</div>` +
    `<div class="stack" id="rail">${rail}</div></div>`;
  fitRail();
  placeCards();
  showClock();
}

// The clock, date, the music's progress, the night clock and the asking screen, every second (only these change,
// not the cards; timers show on the Timer card)
function showClock() {
  const now = new Date();
  const clock = document.getElementById("clock");
  drawNight();
  drawTweaks();
  drawStudy();
  drawAsking();
  reportScreen();

  // The toast goes after its time
  if (toastUntil && Date.now() > toastUntil) {
    document.getElementById("wallToast").classList.remove("show");
    toastUntil = 0;
  }

  drawBig();
  tickCards();
  drawOffice();
  drawGaming();

  // The cards haven't been drawn yet
  if (!clock) {
    return;
  }
  clock.textContent = `${now.getHours() % 12 || 12}:${String(now.getMinutes()).padStart(2, "0")}`;
  document.getElementById("ampm").textContent = now.getHours() < 12 ? "AM" : "PM";
  document.getElementById("date").textContent = now.toLocaleDateString("en-US", {weekday: "long", month: "long",
    day: "numeric"});
  const bar = document.getElementById("musicBar");

  // The music's bar moves on between updates
  if (bar && data.music.duration_ms) {
    const progress = data.music.progress_ms + (Date.now() - fetchedAt);
    bar.style.width = `${Math.min(100, 100 * progress / data.music.duration_ms)}%`;
  }
}

// Note whether Nestor answers: after two missed updates the cards dim with a "Reconnecting" badge, and they come back
// with the first answer
function setOffline(missedOne) {
  missed = missedOne ? missed + 1 : 0;
  const now = missed >= OFFLINE_AFTER;

  // Only a change redraws the cards (there must be something to show)
  if (now !== offline) {
    offline = now;

    // Redraw what's there, dimmed or not
    if (data) {
      renderCards();
    }
  }
}

// Ask Nestor for everything the wall shows, then redraw the cards and tell the scene the weather and the chip's heat
async function refresh() {
  // A failed check keeps what's showing until the next one
  try {
    const reply = await fetch("/wall/state", {cache: "no-store", signal: AbortSignal.timeout(15000)});

    // Only a good answer replaces what's showing
    if (reply.ok) {
      const first = !data;
      data = await reply.json();
      fetchedAt = Date.now();
      missed = 0;
      offline = false;
      setScene(data.weather);
      chipHeat(data.chip_temp);
      renderCards();
      syncCards();
      openAtLeaveTime();

      // ?open=days (or weather, fencing) opens a bigger screen when the page loads, for checking it
      if (first && new URLSearchParams(location.search).get("open")) {
        openBig(new URLSearchParams(location.search).get("open"));
      }
    } else {
      setOffline(true);
    }
  } catch (error) {
    console.warn("The wall couldn't reach Nestor:", error);
    setOffline(true);
  }
}
// Tell Nestor to stop or snooze what's ringing, then say what happened
async function ringButton(what) {
  const alarmAtNight = live.ringing && live.ringing.kind === "alarm" && live.sleeping;

  // A failed call says so rather than nothing
  try {
    const reply = await fetch(`/timers/${what}`, {method: "POST", signal: AbortSignal.timeout(10000)});

    // Say what happened: snoozed, stopped, or the day started
    if (!reply.ok) {
      showToast("Nestor didn't answer; try again");
    } else if (what === "snooze") {
      showToast("Snoozed for 9 minutes");
    } else {
      showToast(alarmAtNight ? "Good morning: stopping the alarm started your day" : "Stopped");
    }
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// The week screen: today in full (what's done faded), then the next 6 days; or next week, from a week today
function daysView() {
  const week = big.weekAhead && data.big.week_next ? data.big.week_next : data.big.week;
  const today = week.today.map((row) => `<div class="bev${row.past ? " past" : ""}"><span class="bt">` +
    `${esc(row.time)}</span><span class="grow"><b>${esc(row.title)}</b>` +
    `${row.tag ? `<span class="chip">${esc(row.tag)}</span>` : ""}` +
    `${row.place ? `<span class="muted"> · ${esc(row.place)}</span>` : ""}` +
    `${row.leave ? `<div class="bleave">${esc(row.leave)}</div>` : ""}` +
    `${row.bring ? `<div class="muted">Bring: ${esc(row.bring)}</div>` : ""}</span></div>`).join("");
  const days = week.days.map((day) => `<div class="bday"><span class="bdname">${esc(day.day)}</span>` +
    `<span class="grow">${day.items.length ? day.items.map(esc).join("<br>") : '<span class="muted">Nothing on</span>'}` +
    "</span></div>").join("");
  return `<div class="bcols"><div><span class="label">${week.ahead ? "" : "Today · "}${esc(week.today_name)}</span>` +
    `${today || '<div class="muted" style="margin-top:6px">Nothing today</div>'}</div>` +
    `<div><span class="label">Coming up</span>${days}</div></div>`;
}

// The weather screen in words: the big rain line, the line under it, and the parts of the day
function weatherView() {
  const weather = data.big.weather;

  // The forecast may not have come in yet
  if (!weather) {
    return '<div class="sbanner">The forecast isn\'t in yet</div>';
  }
  const parts = weather.parts.map((part) => `<div class="spart"><span class="sname">${esc(part.name)}</span>` +
    `<span class="sspan">${esc(part.span)}</span><span class="stemps">${esc(part.temps)}</span>` +
    `<span class="swords">${esc(part.words)}</span><span class="lbar"><i style="width:${Number(part.rain) || 0}%">` +
    "</i></span></div>").join("");
  const note = weather.note ? `<span class="warn">${esc(weather.note)}</span> ` : "";
  return `<div class="sbanner">${esc(weather.banner)}</div><div class="ssub">${note}${esc(weather.under)}</div>` +
    `<div class="sparts">${parts}</div>`;
}

// The men's foil screen: this week's events by day, LIVE with today's stage (just the schedule)
function fencingView() {
  const days = data.big.fencing;

  // A week with nothing on says so
  if (!days.length) {
    return '<div class="sbanner">No men\'s foil this week</div>';
  }
  return days.map((day) => `<div class="fbday"><span class="label">${esc(day.day)}</span>` + day.events.map((event) =>
    `<div class="fbev">${event.live ? '<span class="fday live">LIVE</span>' :
      `<span class="fbtime">${esc(event.time)}</span>`}<span class="grow"><b>${esc(event.name)}</b>` +
    `<div class="muted">${esc([event.where, event.days].filter(Boolean).join(" · "))}` +
    `${event.live && event.stage ? ` · now: ${esc(event.stage)}` : ""}</div>` +
    `${event.stream ? `<div class="fstream">${esc(event.stream)}</div>` : ""}` +
    `${event.stages && event.stages.length ? '<div class="fstages">' + event.stages.map((stage) =>
      `<span class="fstage ${esc(stage.state)}">${esc(stage.name)}</span>`).join("") + "</div>" : ""}` +
    "</span></div>").join("") +
    "</div>").join("");
}

// The trip screen: the Next card on the left (big time, countdown, flight status, terminal and gate, leave line,
// what to bring) and the steps of the trip on the right, the first one lit (orange when it's time to go)
function tripView() {
  const trip = data.big.trip;
  const steps = stepRows(trip.steps, trip.urgent);
  const status = trip.status ? `<span class="nstatus${trip.status_late ? " late" : ""}">${esc(trip.status)}</span>` :
    "";
  return `<div class="tripgrid"><div class="gelcard${trip.urgent ? " urgent" : ""} tripcard">` +
    `<span class="label" style="align-self:flex-start">Next</span><div class="tripbig">${esc(trip.time)}` +
    `<small>${esc(trip.ampm)}</small></div><div class="nsoon" style="text-align:left">${esc(trip.soon)}</div>` +
    `${status}${trip.gate ? `<div>${esc(trip.gate)}</div>` : ""}` +
    `<div class="nleave" style="margin-top:auto">${esc(trip.leave)}</div>` +
    `${trip.bring ? `<div>Bring: ${esc(trip.bring)}</div>` : ""}</div><div class="tsteps">${steps}</div></div>`;
}

// A trip's steps, the first lit (orange when it's time to go): time, a dot for its kind, the line's chip (trains and
// buses), what happens, the line under it and earlier trains
function stepRows(steps, urgent) {
  return steps.map((step, index) => {
    const lit = index === 0 ? (urgent ? " go" : " lit") : "";
    const colour = /^#[0-9a-fA-F]{6}$/.test(step.color || "") ? step.color : "#0e86c4";
    const chip = step.line && step.kind !== "goal" ? `<span class="tsline" style="background:${colour}">` +
      `${esc(step.line)}</span>` : "";
    return `<div class="tstep${lit}"><span class="tstime">${esc(step.time)}</span>` +
      `<span class="tsdot ${esc(step.kind)}"></span><span><div class="tsname${step.warn ? " warn" : ""}">` +
      `${chip}${esc(step.title)}</div>${step.under ? `<div class="tsunder${step.late ? " warn" : ""}">` +
      `${esc(step.under)}</div>` : ""}${step.earlier ? `<div class="tsearly">${esc(step.earlier)}</div>` : ""}` +
      "</span></div>";
  }).join("");
}

// John's journey: what you asked, how long it takes and when you'd be there, his one line, then every step (not
// saved until you tell him to make it a plan)
function journeyView() {
  const journey = data.big.journey;
  return `<div class="tripgrid"><div class="gelcard tripcard"><span class="label" style="align-self:flex-start">` +
    `You asked</span><div style="font-size:15px;font-weight:600">${esc(journey.asked)}</div>` +
    `<div class="tripbig" style="font-size:40px;margin-top:6px">${esc(journey.total)}</div>` +
    `<div class="nsoon" style="text-align:left">there by ${esc(journey.arrive)}</div>` +
    `<div class="nleave" style="margin-top:auto">John: ${esc(journey.line)}</div>` +
    '<div>Say “make it a plan” to save it.</div></div>' +
    `<div class="tsteps">${stepRows(journey.steps, false)}</div></div>`;
}

// One trip's card: the blue card on the left (how far off, the city, nights and dates, the next flight's pill, the
// booking codes, the leave line) and every day's steps on the right, the next one lit (orange when it's time to go)
function tripCardView() {
  const trip = data.big.trips[big.tripId];
  const pill = trip.status ? `<span class="nstatus${trip.status.late ? " late" : ""}">${statusIcon("flight")}` +
    `<span>${esc(trip.status.text)}</span></span>` : "";
  const codes = trip.codes.length ? '<div class="tcodes"><span class="tcap">Codes</span>' +
    trip.codes.map((code) => `<div>${esc(code)}</div>`).join("") + "</div>" : "";
  const days = trip.days.map((day) => `<span class="label tdaylabel">${esc(day.day)}</span>` +
    day.steps.map((step) => tripStepRow(step)).join("")).join("") ||
    '<div class="muted" style="padding:8px">No times for this trip yet</div>';
  return `<div class="tripgrid"><div class="gelcard${trip.urgent ? " urgent" : ""} tripcard">` +
    `<span class="label" style="align-self:flex-start">Trip · ${esc(trip.away)}</span>` +
    `<div class="tripcity">${esc(trip.title)}</div><div>${esc([trip.nights, trip.dates].filter(Boolean).join(" · "))}` +
    `</div>${pill}${codes}${trip.leave ? `<div class="nleave" style="margin-top:auto">${esc(trip.leave)}</div>` : ""}` +
    `</div><div class="tsteps tripdays">${days}</div></div>`;
}

// One step of the trip card: like the trip screen's, lit when it's next (orange when it's time to go) and faded once
// its plan is over
function tripStepRow(step) {
  const lit = step.lit ? ` ${step.lit}` : step.past ? " past" : "";
  const colour = /^#[0-9a-fA-F]{6}$/.test(step.color || "") ? step.color : "#0e86c4";
  const chip = step.line && step.kind !== "goal" ? `<span class="tsline" style="background:${colour}">` +
    `${esc(step.line)}</span>` : "";
  return `<div class="tstep${lit}"><span class="tstime">${esc(step.time)}</span>` +
    `<span class="tsdot ${esc(step.kind)}"></span><span><div class="tsname${step.warn ? " warn" : ""}">${chip}` +
    `${esc(step.title)}${step.under ? `<span class="tsunder${step.late ? " warn" : ""}"> · ${esc(step.under)}` +
    "</span>" : ""}</div></span></div>`;
}

// One trip on the opened Trips list: city and dates, a pill per booking, what to do next when it's close, how far off
// and how many nights; a tap opens its card
function tripListRow(row) {
  const pills = row.bookings.map((booking) => `<span class="bpill"><i class="bdot ${esc(booking.kind)}"></i>` +
    `${esc(booking.text)}</span>`).join("");
  return `<div class="triprow tapme${row.warn ? " soon" : ""}" data-trip="${esc(row.trip)}"><div>` +
    `<div class="tripname">${esc(row.title)}</div><div class="muted ls">${esc(row.under)}</div></div>` +
    `<div class="tripmid"><div class="bpills">${pills}</div>` +
    `${row.next ? `<div class="nleave">${esc(row.next)}</div>` : ""}</div>` +
    `<div class="lv"><div class="${row.warn ? "warn" : ""}">${esc(row.when)}</div>` +
    `<div class="muted ls">${esc(row.nights)}</div></div><span class="tripgo">›</span></div>`;
}

// Open a trip's card (from the Trips list, "‹ Trips" goes back to it)
function openTripCard(id, fromList) {
  big.tripId = String(id || "");
  big.tripBack = Boolean(fromList);
  openBig("tripcard");
}

// One row of an opened list: title and the line under it, the value and how far off it is (orange when soon)
function listRow(row) {
  return `<div class="lrow${row.crossed ? " crossed" : ""}"${crossData(row)}><div class="grow"><div class="lt">` +
    `${esc(row.title)}</div>` +
    `${row.under ? `<div class="muted ls">${esc(row.under)}</div>` : ""}</div><div class="lv"><div>` +
    `${esc(row.value)}</div><div class="ls ${row.warn ? "warn" : "muted"}">${esc(row.when)}</div></div></div>`;
}

// What makes a list item tappable to cross off (or bring back): its kind and id (trips can't be crossed off)
function crossData(row) {
  return row.kind && row.kind !== "trips" && row.id !== "" ? ` data-cross="${esc(row.id)}" data-kind="` +
    `${esc(row.kind)}" data-crossed="${row.crossed ? 1 : 0}"` : "";
}

// Cross a list item off (or bring it back) at once: Nestor marks it and tells the phone, then the screen redraws
async function crossItem(item) {
  // A failed call says so rather than nothing
  try {
    const reply = await fetch("/wall/act", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: "cross", id: item.dataset.cross, kind: item.dataset.kind,
        crossed: item.dataset.crossed === "1"}), signal: AbortSignal.timeout(10000)});
    const done = await reply.json();
    showToast(done.crossed_off !== undefined ? `Crossed off ${done.crossed_off}` : `Brought back ${done.brought_back}`);
    big.closesAt = Date.now() + BIG_SECONDS * 1000;  // a tap inside keeps it open
    await refresh();
    renderBig();
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// The Lists screen: five columns (to do, bills, assignments, trips, packages); a tapped column opens full screen, a
// tapped item is crossed off (or brought back)
function listsView() {
  const columns = data.big.lists.columns;
  const open = columns.find((column) => column.key === big.list);

  // One list open: its rows in full (a trip's own row, which opens its card), with the way back
  if (open) {
    return `<div class="row" style="margin-bottom:6px"><button class="ghost lback" type="button" data-list="">` +
      `‹ All lists</button><span class="label">${esc(open.name)}</span></div>` +
      (open.rows.map(open.key === "trips" ? tripListRow : listRow).join("") ||
      '<div class="sbanner">Nothing here</div>');
  }
  return '<div class="lcols">' + columns.map((column) => `<div class="lcol tapme" data-list="${esc(column.key)}">` +
    `<div class="row"><span class="label${column.key === "todos" ? " todolabel" : ""}">${esc(column.name)}</span>` +
    `<span class="muted small">${column.count}</span></div>` + (column.shown.map((row) =>
      `<div class="lmini${row.crossed ? " crossed" : ""}"${crossData(row)}><b>${esc(row.title)}</b>` +
      `${row.under ? `<span class="muted">${esc(row.under)}</span>` : ""}` +
      `<span class="${row.warn ? "warn" : "muted"}">` +
      `${esc([row.value, row.when].filter(Boolean).join(" · "))}</span></div>`).join("") ||
      '<div class="muted small">Nothing here</div>') +
    `<div class="lmore">${column.more ? `+${column.more} more` : "Tap to open"}</div></div>`).join("") + "</div>";
}

// The Trains screen: both ways from the trip's first station, your plans' trains lit; a tapped train shows its stops
function trainsView() {
  const board = data.big.trains;
  const all = board.ways.flatMap((way) => way.trains);
  const shown = all.find((train) => train.id === big.train);

  // One train's stops, with the way back
  if (shown) {
    return `<div class="row" style="margin-bottom:6px"><button class="ghost lback" type="button" data-stops="">` +
      `‹ Trains</button><span style="font-size:17px;font-weight:600">NJT ${esc(shown.id)} · ${esc(shown.time)} · ` +
      `${esc(shown.track || "Track not posted")} · ${esc(shown.status)}</span></div><div class="tstops">` +
      shown.stops.map((stop) => `<div>${esc(stop.time)} · ${esc(stop.name)}</div>`).join("") + "</div>";
  }
  return '<div class="tcols">' + board.ways.map((way) => `<div><span class="label">${esc(way.name)}</span>` +
    (way.trains.map((train) => `<div class="trow tapme${train.mine ? " mine" : ""}${train.state === "cancelled" ?
      " cancelled" : ""}" data-stops="${esc(train.id)}"><span class="tt">${esc(train.time)}</span>` +
      `<span class="muted">${esc(train.track)}</span><span class="${{late: "warn", cancelled: "bad"}[train.state] ||
      "muted"}">${esc(train.status)}${train.mine ? '<span style="color:#9fd8ff"> · yours</span>' : ""}</span>` +
      `<span class="muted">${esc(train.arrives)}</span></div>`).join("") ||
      '<div class="muted" style="margin-top:6px">No more trains tonight</div>') + "</div>").join("") + "</div>";
}

// Now playing as a poster: the album art fills the card behind the song in big text (show only)
function playingView() {
  const music = data.music;

  // Nothing playing: say so
  if (!music) {
    return '<div class="sbanner">Nothing\'s playing</div>';
  }
  const art = music.art ? ` style="background-image:url('${esc(music.art)}')"` : "";
  return `<div class="poster"${art}></div><div class="posterbody"><div class="ptitle">${esc(music.track)}</div>` +
    `<div class="psub">${esc(music.artists.join(", "))}${music.album ? ` · ${esc(music.album)}` : ""}</div>` +
    '<div class="bar pbar"><i id="bigMusicBar"></i></div></div>';
}

// A bigger screen's title: the plan's for the trip, the station for the trains, else its name
function bigTitle(kind) {
  // The trip and the trains name what they're about
  if (kind === "trip") {
    return esc(data.big.trip.title);
  } else if (kind === "trains") {
    const flipped = data.big.trains.flipped ? '<span class="flipchip">⇄ way back</span>' : "";
    return `Trains · ${esc(data.big.trains.station)}${flipped}<button class="ghost flipbtn" type="button" ` +
      'data-flipscreen="1">⇄</button>';
  } else if (kind === "days" && big.weekAhead) {
    return "Next week";
  } else if (kind === "tripcard") {
    const trip = data.big.trips[big.tripId];
    return `${esc(trip.title)}<span class="muted bigsub">${esc(trip.dates)}</span>`;
  }
  return BIG_TITLES[kind];
}

// Return true if there's something to show on a bigger screen
function bigHasData(kind) {
  const needs = {trip: data.big.trip, lists: data.big.lists, trains: data.big.trains, journey: data.big.journey,
    tripcard: (data.big.trips || {})[big.tripId]};
  return !(kind in needs) || Boolean(needs[kind]);
}

// When the Next card turns orange (time to go), open its trip screen by itself, once per plan (never over the night
// clock, a ringing card or another screen)
function openAtLeaveTime() {
  const next = data.next;
  const key = next ? `${next.title}|${next.time}${next.ampm}` : "";

  // Only once per plan, at its leave time
  if (next && next.urgent && autoOpened !== key && !big.open && !live.ringing && !nightShowing()) {
    autoOpened = key;
    openBig("trip");
  }
}

// Open a bigger screen over the wall, closing by itself after 30 seconds; the hare steps aside to the big tree
function openBig(kind) {
  // Only screens there's data for
  if (!data || !BIG_TITLES[kind] || !bigHasData(kind)) {
    return;
  }
  big.open = kind;
  big.list = "";
  big.train = "";
  big.weekAhead = false;
  asking = null;
  big.closesAt = Date.now() + (kind === "journey" ? JOURNEY_SECONDS : BIG_SECONDS) * 1000;
  wall.bigOpen = true;
  renderBig();
}

// Close the bigger screen and go back to the wall
function closeBig() {
  big.open = null;
  wall.bigOpen = false;
  asking = null;
  renderBig();
}

// Draw the bigger screen, or nothing when none is open
function renderBig() {
  const holder = document.getElementById("big");
  holder.classList.toggle("open", Boolean(big.open));

  // Nothing open: empty
  if (!big.open) {
    holder.innerHTML = "";
    return;
  }
  const views = {cards: typesView, days: daysView, weather: weatherView, fencing: fencingView, trip: tripView,
    lists: listsView, tripcard: tripCardView,
    trains: trainsView, playing: playingView, journey: journeyView};
  const flip = FLIPS[big.open] ? `<button class="ghost" type="button" data-flip="${FLIPS[big.open][0]}">` +
    `${FLIPS[big.open][1]}</button>` : "";
  const unsaved = big.open === "journey" ? '<span class="label unsaved">Planned by John · not saved</span>' : "";
  const urgent = (big.open === "trip" && data.big.trip.urgent) || (big.open === "tripcard" &&
    data.big.trips[big.tripId].urgent) ? " urgent" : "";
  const back = big.open === "tripcard" && big.tripBack ? '<button class="ghost" type="button" data-tripback="1">' +
    "‹ Trips</button>" : "";
  holder.innerHTML = `<div class="bigcard glass${urgent}"><div class="bighead">${back}<span class="bigtitle">` +
    `${bigTitle(big.open)}</span>${unsaved}${flip}<span class="grow"></span>` +
    '<span class="bigclose" id="bigCountdown"></span>' +
    '<button class="ghost" type="button" data-big="close">Close</button></div>' +
    `<div class="bigbody">${views[big.open]()}</div></div>`;
  drawBig();
}

// Count down to closing by itself, and close when the time is up
function drawBig() {
  // Only while a screen is open
  if (!big.open) {
    return;
  }

  // A tile that asked to delete goes back to normal when nobody answers
  if (asking && Date.now() > asking.until) {
    asking = null;
    renderBig();
    return;
  }
  // John's journey stays while he's talking about it
  if (big.open === "journey" && live.john !== "idle") {
    big.closesAt = Math.max(big.closesAt, Date.now() + BIG_SECONDS * 1000);
  }
  const left = Math.ceil((big.closesAt - Date.now()) / 1000);

  // Time's up: back to the wall
  if (left <= 0) {
    closeBig();
    return;
  }
  document.getElementById("bigCountdown").textContent = `Closes in ${left} s`;
  const bar = document.getElementById("bigMusicBar");

  // The poster's bar moves on like the card's
  if (bar && data.music && data.music.duration_ms) {
    const progress = data.music.progress_ms + (Date.now() - fetchedAt);
    bar.style.width = `${Math.min(100, 100 * progress / data.music.duration_ms)}%`;
  }
}

// What the open screen is showing, in a few words for John: the list or train opened, next week, the station
function screenDetail() {
  const trains = data && data.big.trains;

  // Name the part of the screen that's open
  if (big.open === "lists" && big.list) {
    return `${big.list} open`;
  } else if (big.open === "trains" && big.train) {
    return `stops of train ${big.train}`;
  } else if (big.open === "trains" && trains) {
    return `${trains.station}${trains.flipped ? ", flipped to the way back" : ""}`;
  } else if (big.open === "days" && big.weekAhead) {
    return "next week";
  } else if (big.open === "tripcard" && data && (data.big.trips || {})[big.tripId]) {
    return `${data.big.trips[big.tripId].title} trip`;
  }
  return "";
}

// Tell Nestor what the wall shows (when it changes, and every minute), so John can see it
function reportScreen() {
  const name = officeShowing() ? "office" : gamingShowing() ? "gaming" :
    Object.keys(BIG_VIEWS).find((view) => BIG_VIEWS[view] === big.open) || big.open || "";
  const shown = {open: name, detail: screenDetail(), night: nightShowing(), off: isOff(),
    cards: cardStack.slice().reverse().map((item) => item.card.name),
    card_ids: cardStack.map((item) => item.card.id), layout: document.getElementById("rail") ? wallLayout() : null,
    lite: liteCause()};
  const text = JSON.stringify(shown);

  // Only a change, or a minute gone by
  if (text === reported && Date.now() - reportedAt < REPORT_SECONDS * 1000) {
    return;
  }
  reported = text;
  reportedAt = Date.now();
  shown.closes = big.open ? `closes in ${Math.max(0, Math.ceil((big.closesAt - Date.now()) / 1000))} s` : "";
  shown.fps = Math.round(frameRate);  // Sent along, but a new rate alone doesn't make a report
  fetch("/wall/screen", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(shown),
    signal: AbortSignal.timeout(10000)}).catch(() => {});
}

// Turn the Trains screen around (its title's ⇄), or open it the way back (the rail card's ⇄): Nestor fetches the
// other station's board, then the screen shows it
async function flipTrains(action, open) {
  // A failed call says so rather than nothing
  try {
    await fetch("/wall/act", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action}), signal: AbortSignal.timeout(10000)});
    await refresh();

    // Open it, or redraw the one that's open
    if (open) {
      openBig("trains");
    } else {
      renderBig();
    }
    glow(".bigcard");
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// Do what John asked on the wall, like a tap would, and glow what changed
function runCommand(command) {
  const args = command.args || {};

  // Each command by name
  if (command.action === "list") {
    openBig("lists");
    big.list = args.key || "";
    renderBig();
    glow(".bigcard");
  } else if (command.action === "week") {
    openBig("days");
    big.weekAhead = Boolean(args.ahead);
    renderBig();
    glow(".bigcard");
  } else if (command.action === "stops") {
    // The Trains screen opens first when it isn't
    if (big.open !== "trains") {
      openBig("trains");
    }
    const all = big.open === "trains" ? data.big.trains.ways.flatMap((way) => way.trains) : [];
    const wanted = String(args.time || "").trim();
    const train = all.find((item) => wanted && item.time.startsWith(wanted.replace(/\s*(am|pm)$/i, "")));
    big.train = train ? train.id : "";
    renderBig();
    glow(".bigcard");
  } else if (command.action === "scroll") {
    const body = document.querySelector(".bigbody");

    // Only an open screen scrolls
    if (body) {
      body.scrollBy({top: (args.way === "up" ? -1 : 1) * body.clientHeight * 0.8, behavior: "smooth"});
      big.closesAt = Date.now() + BIG_SECONDS * 1000;
    }
  } else if (command.action === "card" && args.card) {
    pushCard(args.card);
  } else if (command.action === "card_close") {
    closeCard(args.name);
  } else if (command.action === "card_keep_up") {
    keepCard(args.name);
  } else if (command.action === "wake") {
    wokeUntil = Date.now() + WAKE_SECONDS * 1000;
    showClock();
  }
}

// Stop John wherever he is in a conversation, or whatever he's saying on his own (a tap anywhere while he talks)
async function stopJohn() {
  // A failed call says so rather than nothing
  try {
    const reply = await fetch("/john/stop", {method: "POST", signal: AbortSignal.timeout(10000)});
    showToast(reply.ok ? "Stopped John" : "Nestor didn't answer; try again");
  } catch (error) {
    showToast("Nestor didn't answer; try again");
  }
}

// Taps on the wall: any tap stops John while he's busy; otherwise John's office (its own taps while it shows, and a tap
// on the hare opens it), Stop and Snooze, the bigger screens' cards and Close, and a touch on the night clock shows the
// full wall for 30 seconds
function onTap(event) {
  const button = event.target.closest("[data-ring]");
  const close = event.target.closest("[data-big]");
  const open = event.target.closest("[data-open]");
  const list = event.target.closest("[data-list]");
  const stops = event.target.closest("[data-stops]");
  const flip = event.target.closest("[data-flip]");
  const flipOn = event.target.closest("[data-flipon]");
  const flipScreen = event.target.closest("[data-flipscreen]");
  const cross = event.target.closest("[data-cross]");
  const cardTap = event.target.closest("[data-cclose], [data-ckeep], [data-cfav], [data-ctimer]");
  const slotCard = event.target.closest(".cardholder[data-size] .cardbox, .cardholder.opened .cardbox");
  const keepTap = event.target.closest("[data-ckeepcard]");
  const cardsOpen = event.target.closest("[data-cardsopen]");
  const mic = event.target.closest("[data-mic]");
  const tripTap = event.target.closest("[data-trip]");
  const tripOpen = event.target.closest("[data-tripopen]");
  const tripBack = event.target.closest("[data-tripback]");

  // The tap that ends a hold was the hold, not a tap
  if (skipClick) {
    skipClick = false;
    return;
  }

  // John in a conversation, or saying something on his own (an alert, Claude's news, the briefing; a ringing alarm
  // keeps its own Stop and Snooze)
  const talking = wall.john !== "idle" || (live.speaking && !live.ringing);

  // A tap on the dark screen shows the wall for 30 seconds (and stops him if he's talking); while John talks any tap
  // stops him; otherwise the office's own taps (a card over the office keeps its own), the gaming loft's (its
  // ring card and cards keep their own), a ring button, Close, a ⇄, a card that opens its screen, the laptop
  // (his gaming loft), the hare (his office), or the night clock
  if (isOff()) {
    // One tap both stops him and wakes the screen
    if (talking) {
      stopJohn();
    }
    wokeUntil = Date.now() + WAKE_SECONDS * 1000;
    drawTweaks();
  } else if (mic) {
    flipMic();
  } else if (typeTap(event)) {
    return;  // the card types' taps answer John rather than stop him
  } else if (talking) {
    stopJohn();
  } else if (officeShowing() && !event.target.closest("#cardlayer .cardbox")) {
    officeTap(event);
  } else if (gamingShowing() && !button && !event.target.closest("#cardlayer .cardbox")) {
    gamingTap(event);
  } else if (button) {
    ringButton(button.dataset.ring);
  } else if (close) {
    closeBig();
  } else if (cardTap && !big.open) {
    const kind = cardTap.dataset.cclose ? "close" : cardTap.dataset.ckeep ? "keep" : cardTap.dataset.cfav ? "fav" :
      "timer";
    cardButton(kind, cardTap.dataset.ctimer || "", cardTap.closest("[data-cid]").dataset.cid);
  } else if (slotCard && !big.open) {
    openSlotCard(slotCard.dataset.cid);
  } else if (big.open === "cards" && keepTap) {
    asking = null;
    renderBig();
  } else if (cardsOpen && !big.open) {
    openBig("cards");
  } else if (big.open === "lists" && tripTap) {
    openTripCard(tripTap.dataset.trip, true);
  } else if (big.open === "tripcard" && tripBack) {
    openBig("lists");
    big.list = "trips";
    renderBig();
  } else if (tripOpen && !big.open) {
    openTripCard(tripOpen.dataset.tripopen, false);
  } else if (big.open === "lists" && cross) {
    crossItem(cross);
  } else if (big.open === "trains" && flipScreen) {
    flipTrains("flip", false);
  } else if (flipOn && !big.open) {
    flipTrains("flip_on", true);
  } else if (big.open && flip) {
    openBig(flip.dataset.flip);
  } else if (big.open && (list || stops)) {
    big.list = list ? list.dataset.list : big.list;
    big.train = stops ? stops.dataset.stops : big.train;
    big.closesAt = Date.now() + BIG_SECONDS * 1000;  // a tap inside keeps it open
    renderBig();
  } else if (open && !big.open) {
    openBig(open.dataset.open);
  } else if (!big.open && !officeShowing() && overLaptop(event)) {
    openGaming();
  } else if (!big.open && !officeShowing() && overHare(event)) {
    openOffice();
  } else if (event.target.closest("#night")) {
    wokeUntil = Date.now() + WAKE_SECONDS * 1000;
    drawNight();
  }
}

// Follow Nestor's live feed: John's state, what's ringing, the sleeping period and the timers (the browser reconnects
// by itself if it drops)
function followLive() {
  const feed = new EventSource("/wall/live");
  feed.addEventListener("live", (event) => {
    const before = live;
    live = JSON.parse(event.data);
    studyHeard();
    syncTypeCards();

    // A Nestor that started after this page loaded may have a newer page: load it
    if (before.started && live.started && live.started !== before.started) {
      location.reload();
      return;
    }
    wall.john = live.john;
    wall.ringing = Boolean(live.ringing);
    wall.sleeping = live.sleeping;
    wall.johnWindow = live.john_window || 0;

    // A new follow-up starts the glow's dimming from now
    if (live.john === "followup" && before.john !== "followup") {
      wall.followupSince = performance.now();
    }
    const request = live.big;
    document.getElementById("cardlayer").classList.toggle("ringing", wall.ringing);  // Side cards and sheets step aside

    // The mic muted or unmuted redraws its button
    if (data && before.muted !== live.muted) {
      renderCards();
    }

    // A ring starting, ending or changing redraws the left card (and a new ring closes a bigger screen)
    if (data && JSON.stringify(before.ringing) !== JSON.stringify(live.ringing)) {
      renderCards();

      // Stop and Snooze must be reachable
      if (live.ringing) {
        closeBig();
      }
    }

    // A new ask from John opens or closes a bigger screen (one asked before the page loaded is only noted)
    if (bigSeen === null) {
      bigSeen = request ? request.id : 0;
    } else if (request && request.id !== bigSeen) {
      bigSeen = request.id;

      // Close (John's office and gaming loft too), open his office or his loft, open John's journey with what it
      // brought, or open the screen asked for
      if (request.view === "close") {
        closeBig();
        closeOffice();
        closeGaming();
      } else if (request.view === "office") {
        openOffice();
      } else if (request.view === "gaming") {
        openGaming();
      } else if (request.view === "journey" && request.data && data) {
        data.big.journey = request.data;
        openBig("journey");
      } else if (request.view === "tripcard" && request.data) {
        openTripCard(request.data.id, false);
      } else {
        openBig(BIG_VIEWS[request.view]);
      }
      glow(".bigcard");
    }
    const commands = live.commands || [];

    // New commands from John act on the wall (ones sent before the page loaded are only noted)
    if (commandSeen === null) {
      commandSeen = commands.length ? commands[commands.length - 1].id : 0;
    } else {
      // Each new one, oldest first
      for (const command of commands.filter((item) => item.id > commandSeen)) {
        commandSeen = command.id;
        runCommand(command);
      }
    }
    const tweaksBefore = before.tweaks || {};
    const tweaks = live.tweaks || {};

    // Hidden cards change the rail, which glows
    if (data && JSON.stringify(tweaksBefore.hidden) !== JSON.stringify(tweaks.hidden)) {
      renderCards();
      glow("#rail");
    }

    // A flipped Trains screen or another station needs its new board, then the open screen is drawn again
    if (data && (tweaksBefore.flipped !== tweaks.flipped || tweaksBefore.station !== tweaks.station)) {
      refresh().then(() => big.open === "trains" && renderBig());
    }
    showClock();
  });
}
document.getElementById("screen").addEventListener("click", onTap);
document.getElementById("screen").addEventListener("pointerdown", holdStart);
document.getElementById("screen").addEventListener("pointermove", holdMove);
document.getElementById("screen").addEventListener("pointerup", holdCancel);
document.getElementById("screen").addEventListener("pointercancel", holdCancel);
document.getElementById("screen").addEventListener("contextmenu", (event) => event.preventDefault());  // no menu
refresh();
followLive();
setInterval(refresh, REFRESH_SECONDS * 1000);
setInterval(showClock, 1000);

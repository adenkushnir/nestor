// The wall cards' kit: how every piece and every card is drawn, at every size (small, medium and wide in a slot, the
// side card and the sheet). Shared by the wall page and Claude Desktop's previews, so both look the same. Drawing
// only: the caller says which timers run.
const COMPACT_SIZES = ["small", "medium", "wide"];  // sizes that sit in a slot
const SIZE_BOXES = {small: [321, 135], medium: [321, 210], wide: [436, 92]};  // their width and height
const TIME_PIECES = ["clock", "countdown", "days_until", "timer"];  // pieces that change every second
// Custom code gets no internet, and draws on the card's glass (a dark page like the wall, so its background is clear)
const CUSTOM_GUARD = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src ' +
  "'unsafe-inline'; style-src 'unsafe-inline'; img-src data:\"><meta name=\"color-scheme\" content=\"dark\">";

// Make text safe to put in the page (titles and places come from your calendar, cards from John)
function esc(text) {
  return String(text ?? "").replace(/[&<>"']/g, (character) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
    "'": "&#39;"})[character]);
}

// How long until a time, as a countdown reads: "2 d 4 h", "4 h 12 min", "12:05", or "Now"
function untilText(iso) {
  const left = Math.floor((new Date(iso).getTime() - Date.now()) / 1000);

  // Days, hours, minutes and seconds as they suit
  if (!iso || Number.isNaN(left)) {
    return "…";
  } else if (left <= 0) {
    return "Now";
  } else if (left >= 86400) {
    return `${Math.floor(left / 86400)} d ${Math.floor(left % 86400 / 3600)} h`;
  } else if (left >= 3600) {
    return `${Math.floor(left / 3600)} h ${Math.floor(left % 3600 / 60)} min`;
  }
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

// A small picture before a piece's text (a team's logo, a weather sign), when it has one
function iconHtml(src, kind) {
  return src ? `<img class="${kind}" src="${esc(src)}" alt="">` : "";
}

// How many of a list's or rows' lines to show: the card's own limit in a slot (no "+3 more" there; a tap opens it big),
// and when it's big, its limit (or all, up to 12, for a slot card opened big) with how many more there are
function shownLines(piece, lines, view) {
  const limit = view.compact ? piece.max : view.opened ? lines.length : piece.max || lines.length;
  const shown = lines.slice(0, limit);
  return [shown, view.compact ? 0 : Math.max(0, (piece.total || lines.length) - shown.length)];
}

// Rows: text (with a small line after it and an icon before it) and a value on the right; 1-2 rows draw big like a
// scoreboard, more draw compact like a list, and "+3 more" says what didn't fit
function rowsHtml(rows, more) {
  const big = rows.length <= 2;
  const drawn = rows.map((row) => `<div class="crow${row.bold ? " lead" : ""}"><span class="crt">` +
    `${iconHtml(row.icon, "cricon")}${esc(row.text)}${row.sub ? `<span class="crs">${esc(row.sub)}</span>` : ""}` +
    `</span><span class="crv${row.warn ? " warn" : ""}">${esc(row.value)}</span></div>`).join("");
  const extra = more ? `<div class="cmore">+${more} more</div>` : "";
  return `<div class="crows ${big ? "rowsbig" : "rowslist"}">${drawn}</div>${extra}`;
}

// The live timer behind a timer piece (by its label), or undefined when it isn't running
function runningTimer(piece, timers) {
  const label = String(piece.label || "").toLowerCase();
  return (timers || []).find((chip) => chip.label.toLowerCase() === label);
}

// One piece of a card (clocks, countdowns and timers are worked out here, every second); view: {timers, compact (in a
// slot), opened (a slot card shown big)}
function pieceHtml(piece, view) {
  const label = piece.label ? `<div class="muted clabel">${esc(piece.label)}</div>` : "";

  // Each kind of piece its own way
  if (piece.type === "big") {
    return `<div class="cbigrow">${iconHtml(piece.icon, "cbigicon")}<div class="cbig">${esc(piece.text)}` +
      `<small>${esc(piece.unit || "")}</small></div></div>${label}`;
  } else if (piece.type === "line") {
    return `<div class="cline">${iconHtml(piece.icon, "clineicon")}${esc(piece.text)}</div>`;
  } else if (piece.type === "list") {
    const [items, more] = shownLines(piece, piece.items || [], view);
    return '<div class="clist">' + items.map((item) => `<div>${esc(item)}</div>`).join("") + "</div>" +
      (more ? `<div class="cmore">+${more} more</div>` : "");
  } else if (piece.type === "rows") {
    return rowsHtml(...shownLines(piece, piece.rows || [], view));
  } else if (piece.type === "score") {
    const left = Number(piece.left_score);
    const right = Number(piece.right_score);
    const lead = Number.isNaN(left) || Number.isNaN(right) || left === right ? "" : left > right ? "left" : "right";
    return rowsHtml([{text: piece.left, value: piece.left_score, bold: lead === "left"},
      {text: piece.right, value: piece.right_score, bold: lead === "right"}], 0);
  } else if (piece.type === "bar") {
    const percent = Math.max(0, Math.min(100, Number(piece.percent) || 0));
    return `<div class="bar cbar"><i style="width:${percent}%"></i></div>` +
      `${piece.text ? `<div class="muted cline">${esc(piece.text)}</div>` : ""}`;
  } else if (piece.type === "clock") {
    const time = new Date().toLocaleTimeString("en-US", {timeZone: piece.zone || undefined, hour: "numeric",
      minute: "2-digit"});
    const day = new Date().toLocaleDateString("en-US", {timeZone: piece.zone || undefined, weekday: "long"});
    const named = piece.label ? ` · ${esc(piece.label)}` : "";
    return `<div class="cbig">${esc(time)}</div><div class="muted clabel">${esc(day)}${named}</div>`;
  } else if (piece.type === "countdown") {
    return `<div class="cbig">${esc(untilText(piece.to))}</div>${label}`;
  } else if (piece.type === "days_until") {
    const days = Math.ceil((new Date(piece.to).getTime() - Date.now()) / 86400000);
    return `<div class="cbig">${Number.isNaN(days) ? "…" : Math.max(0, days)}<small> days</small></div>${label}`;
  } else if (piece.type === "chart") {
    const values = (piece.points || []).map((point) => point[1]);
    const low = Math.min(...values);
    const spread = (Math.max(...values) - low) || 1;
    const path = values.map((value, index) => `${(index * 300 / Math.max(1, values.length - 1)).toFixed(0)},` +
      `${(80 - (value - low) * 70 / spread).toFixed(0)}`).join(" ");
    return values.length ? `<svg class="cchart" viewBox="0 0 300 90" preserveAspectRatio="none">` +
      `<polyline points="${path}"/></svg>${label}` : `<div class="muted cline">No history yet</div>${label}`;
  } else if (piece.type === "picture") {
    return piece.src ? `<img class="cpic" src="${esc(piece.src)}" alt="">` : "";
  } else if (piece.type === "custom") {
    return `<iframe class="ccustom" sandbox="allow-scripts" srcdoc="${esc(CUSTOM_GUARD + (piece.html || ""))}">` +
      "</iframe>";
  } else if (piece.type === "timer") {
    const chip = runningTimer(piece, view.timers);
    const left = chip ? untilText(chip.ends) : `${piece.minutes || ""}:00`;
    return `<div class="cbig">${esc(left)}</div>${label}<div class="row"><button class="gel cbtn" type="button" ` +
      `data-ctimer="${chip ? "stop" : "start"}">${chip ? "Stop" : "Start"}</button><button class="ghost cbtn" ` +
      'type="button" data-ctimer="reset">Reset</button></div>';
  }
  return "";
}

// One card: its label (kind and name) with its status, how many wait under it or the dots of the cards taking turns,
// its pieces, a note when it couldn't update, and Close / Keep up / Favourite on the side card and the sheet.
// options: size (the card's own, or "side" when it's opened big), under, turn ([this one, how many]), keepUp, timers
function cardHtml(card, options) {
  // John's card types draw themselves (on the wall page; Desktop's previews don't have them)
  if (card.type && typeof typeCardHtml === "function") {
    return typeCardHtml(card, options);
  }
  const size = options.size || card.size;
  const compact = COMPACT_SIZES.includes(size);
  const where = compact ? `compact c${size}` : size === "sheet" ? "cardsheet" : "cardside";
  const under = options.under ? `<span class="cstack">+${options.under}</span>` : "";
  const status = card.status ? `<span class="cstat${card.alert ? " alert" : ""}">` +
    `${card.alert ? '<span class="cdot"></span>' : ""}${esc(card.status)}</span>` : "";
  const turn = options.turn && options.turn[1] > 1 ? '<span class="cdots">' + Array.from({length: options.turn[1]},
    (_, index) => `<i${index === options.turn[0] ? ' class="on"' : ""}></i>`).join("") + "</span>" : "";
  const asOf = card.updated ? `as of ${esc(card.updated.slice(11, 16))} · ` : "";
  const failed = card.error ? `<div class="muted small">${asOf}couldn't update</div>` : "";
  const buttons = compact ? "" : '<div class="cbtns"><button class="ghost" type="button" data-cclose="1">Close' +
    "</button></div>";  // the Custom card closes like the type cards (no Keep up or Favourite)
  const view = {timers: options.timers, compact, opened: size !== card.size};
  return `<div class="glass cardbox ${where}" data-cid="${esc(card.id)}" style="--k:${esc(card.colour)}">` +
    `<div class="chead"><span class="label klabel">${esc(card.name)}</span>${under}` +
    `${status}${turn}</div>${card.pieces.map((piece) => pieceHtml(piece, view)).join("")}${failed}${buttons}</div>`;
}

// Return true if a card has pieces that change every second (so it's drawn again each second)
function cardMoves(card) {
  // A type card ticks when it shows a running time (a timer, a clock, buses' minutes, when to leave)
  if (card.type) {
    return ["timer", "clock", "buses", "trip"].includes(card.type);
  }
  return card.pieces.some((piece) => TIME_PIECES.includes(piece.type));
}

// Hand each custom piece in a drawn card the card's values, their history over the week and its size: once its code
// has loaded, then again whenever they change (the code keeps running and hears each one as a "message")
function feedCustom(holder, card) {
  const custom = card.pieces.filter((piece) => piece.type === "custom");

  // Each custom piece's frame, in order
  holder.querySelectorAll(".ccustom").forEach((frame, index) => {
    const piece = custom[index] || {};
    frame.latest = {values: piece.values || {}, history: piece.history || []};
    const send = () => {
      frame.fed = JSON.stringify(frame.latest);
      frame.contentWindow.postMessage(Object.assign({size: {width: frame.clientWidth, height: frame.clientHeight}},
        frame.latest), "*");
    };

    // Running code hears what changed; new code hears it all once it has loaded
    if (frame.loaded && frame.fed !== JSON.stringify(frame.latest)) {
      send();
    } else if (!frame.loaded && !frame.waiting) {
      frame.waiting = true;
      frame.addEventListener("load", () => {
        frame.loaded = true;
        send();
      });
    }
  });
}

// The parts of a drawn card in order, custom code by its code and everything else as "-" (two cards with the same
// marks have their custom code in the same places)
function partMarks(parts) {
  return parts.map((part) => part.nodeName === "IFRAME" ? part.getAttribute("srcdoc") : "-").join("\u0000");
}

// Draw a card into its holder, keeping custom code running: when the same code sits in the same places, everything
// around it is drawn again and the code is handed the new values; otherwise the whole card is drawn afresh
function drawCard(holder, html, card) {
  const fresh = document.createElement("template");
  fresh.innerHTML = html;
  const before = holder.firstElementChild;
  const after = fresh.content.firstElementChild;
  const oldParts = before ? [...before.childNodes] : [];
  const newParts = [...after.childNodes];

  // The same code in the same places keeps running; anything else starts over
  if (before && before.querySelector(".ccustom") && partMarks(oldParts) === partMarks(newParts)) {
    before.className = after.className;
    before.setAttribute("style", after.getAttribute("style") || "");
    before.dataset.cid = after.dataset.cid;

    // Each part but the code is swapped for its new self
    newParts.forEach((part, index) => {
      // Custom code stays where it is
      if (part.nodeName !== "IFRAME") {
        before.replaceChild(part, oldParts[index]);
      }
    });
  } else {
    holder.replaceChildren(after);
  }
  feedCustom(holder, card);
}

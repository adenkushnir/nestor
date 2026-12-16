// The study session's full-screen card: two big lines ("Focus" / "until five."), a small line updated once a
// minute, and a thin bar along the bottom that fills as the block goes by. Nestor sends every stretch of the session
// with its words (live.study.segments); this picks the one for now, fills in the minutes left, and draws it light
// before sunset and dark after. Hidden while something else rings, a bigger screen or John's office is open, or it was
// closed. While one of its own switches rings, it comes up (even when closed) with the switch's words as its big lines
// and a Stop button under them, then goes back to how it was.
const STUDY_WIDTH = 704;  // The widest a big line may be: the wall's 800 less 48 on each side
const STUDY_SIZE = 118;  // The big lines' size when they fit
let studyDrawn = "";  // What the card last drew, so the words are only redrawn when they change
let studyClosing = "";  // The session whose Close was just tapped (hidden until Nestor's word arrives)

// The stretch of the session that holds now, or null
function studySegment(now) {
  const segments = (live.study && live.study.segments) || [];
  return segments.find((segment) => new Date(segment.from) <= now && now < new Date(segment.to)) || null;
}

// Minutes in words: "1 minute", "24 minutes"
function studyMinutes(minutes) {
  return minutes === 1 ? "1 minute" : `${minutes} minutes`;
}

// The study switch ringing now ({line1, line2} from Nestor), or null when nothing (or something else) rings
function studyRing() {
  return live.study && live.ringing && live.ringing.kind === "study" ? live.ringing : null;
}

// Is the card up now: always while its own switch rings, otherwise unless it was closed or something covers it
function studyShowing(now) {
  return Boolean(studyRing() || (live.study && !live.study.closed && studyClosing !== live.study.id &&
    studySegment(now) && !live.ringing && !big.open && !officeShowing()));
}

// Light before sunset (from sunrise), dark after
function studyTheme(now) {
  const minutes = now.getHours() * 60 + now.getMinutes();
  return minutes >= wall.sunrise && minutes < wall.sunset ? "light" : "dark";
}

// Draw the card (every second, from the wall's clock): the words only when they change, the bar every time
function drawStudy() {
  const card = document.getElementById("study");
  const now = new Date();
  const showing = studyShowing(now);
  card.classList.toggle("on", showing);

  // Nothing more while it's hidden
  if (!showing) {
    studyDrawn = "";
    return;
  }
  wall.night = true;  // the scene rests behind the card
  const ring = studyRing();
  const segment = studySegment(now) || {line1: "", line2: "", tone: "gray", small: "", bar: "full"};
  const left = Math.max(1, Math.ceil((new Date(segment.to) - now) / 60000));
  const small = segment.small.replace("{left}", studyMinutes(left));
  const theme = studyTheme(now);
  const words = ring ? [ring.line1 || ring.title, ring.line2 || ""] : [segment.line1, segment.line2];
  const key = JSON.stringify([words, segment.tone, ring ? "ringing" : small, theme]);

  // New words (or a new look): draw them, and shrink the big lines if one doesn't fit
  if (key !== studyDrawn) {
    studyDrawn = key;
    card.className = `studycard on ${theme} ${segment.tone}${ring ? " ringing" : ""}`;
    const under = ring ? '<button class="studystop" type="button">Stop</button>' :
      `<div class="studysmall">${esc(small)}</div>`;
    card.innerHTML = '<button class="studyclose" type="button">Close</button><div class="studywords">' +
      `<div class="studyline">${esc(words[0])}</div><div class="studyline second">${esc(words[1])}</div>` +
      `${under}</div><div class="studybar"><div class="studyfill"></div></div>`;
    card.querySelector(".studyclose").addEventListener("click", closeStudy);

    // Stop goes straight to Nestor, whatever else the wall is doing
    if (ring) {
      card.querySelector(".studystop").addEventListener("click", stopStudyRing);
    }
    fitStudyLines(card);
  }
  const fill = segment.bar === "full" ? 1 : segment.bar === "empty" ? 0 :
    (now - new Date(segment.from)) / (new Date(segment.to) - new Date(segment.from));
  card.querySelector(".studyfill").style.width = `${Math.min(100, Math.max(0, fill * 100)).toFixed(2)}%`;
}

// Shrink both big lines together until the wider one fits
function fitStudyLines(card) {
  const lines = Array.from(card.querySelectorAll(".studyline"));

  // Each line at its full size first
  for (const line of lines) {
    line.style.fontSize = `${STUDY_SIZE}px`;
  }
  const widest = Math.max(...lines.map((line) => line.scrollWidth));

  // Only a line that's too wide shrinks them
  if (widest > STUDY_WIDTH) {
    const size = Math.floor(STUDY_SIZE * STUDY_WIDTH / widest);

    // Both lines the same size
    for (const line of lines) {
      line.style.fontSize = `${size}px`;
    }
  }
}

// Stop the switch that's ringing (as the ring card's Stop does); the card goes back to how it was once Nestor says so
function stopStudyRing(event) {
  event.stopPropagation();  // the wall's own tap handling stays out of it
  ringButton("stop");
}

// Close the card: it stays closed until it's asked for again ("pull up the study timer")
function closeStudy(event) {
  event.stopPropagation();  // the wall's own tap handling stays out of it
  studyClosing = live.study ? live.study.id : "";
  drawStudy();
  fetch("/wall/act", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action: "study_close"}), signal: AbortSignal.timeout(10000)}).then((reply) => {
    // Refused: the card comes back
    if (!reply.ok) {
      throw new Error(`Nestor answered ${reply.status}`);
    }
  }).catch(() => {
    studyClosing = "";
    showToast("Nestor didn't answer; try again");
  });
}

// Nestor's word on the session came in: once it has the Close (or the session changed), its word counts again
function studyHeard() {
  // Still waiting for Nestor to note the Close
  if (live.study && live.study.id === studyClosing && !live.study.closed) {
    return;
  }
  studyClosing = "";
}

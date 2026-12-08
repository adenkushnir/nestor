// The laptop demo page: keeps the chat, John's state and the controls in step with Nestor's live feed, sends typed
// questions, the hold-to-talk button (or space bar), the Hey John switch, and time and weather changes
const PRESETS = [["Dawn", "06:40"], ["Morning", "08:30"], ["Noon", "12:30"], ["Golden hour", "15:30"],
  ["Sunset", "16:20"], ["Evening", "18:40"], ["Night", "21:30"], ["Bedtime", "23:15"]];
const WEATHERS = [["clear", "Clear"], ["partly", "Partly cloudy"], ["overcast", "Overcast"], ["wet", "Rain"],
  ["storm", "Storm"], ["snow", "Snow"], ["fog", "Fog"]];
const STATES = {idle: "Ready", listening: "Listening…", thinking: "Thinking…", talking: "Talking", followup: "Listening…"};
let page = {offset_ms: 0, weather: "", hands_free: false, ears_ready: false, john: "idle", chat: []};
let shownChat = "";
let sliding = false;
let holding = false;

// Send a change to Nestor and take the state it answers with
async function post(path, body) {
  // Nestor may be restarting
  try {
    const reply = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)});
    return reply.ok ? await reply.json() : null;
  } catch (error) {
    return null;
  }
}

// The demo's time now, from the server's offset
function demoNow() {
  return new Date(Date.now() + page.offset_ms);
}

// A Date as "6:42 PM"
function clockText(moment) {
  return moment.toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"});
}

// Show the ticking demo clock, and the slider where it is (unless it's being dragged)
function showTime() {
  const now = demoNow();
  document.getElementById("readout").textContent = clockText(now);
  // Leave the slider alone while it's held
  if (!sliding) {
    document.getElementById("timeRange").value = now.getHours() * 60 + now.getMinutes();
  }
}

// The slider's value as "HH:MM"
function sliderTime() {
  const minutes = Number(document.getElementById("timeRange").value);
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

// Draw the chat log, John's state and the switches from the page state
function render() {
  const chatText = JSON.stringify(page.chat);
  // Only a changed log is drawn again
  if (chatText !== shownChat) {
    shownChat = chatText;
    const log = document.getElementById("log");
    log.innerHTML = "";
    // An empty log says how to start
    if (!page.chat.length) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Type a question, hold the talk button (or the space bar), or turn on “Hey John”.";
      log.appendChild(empty);
    }
    // Each line of the conversation
    for (const line of page.chat) {
      const bubble = document.createElement("div");
      bubble.className = `msg ${line.who}`;
      // What was said gets a small label saying how
      if (line.how) {
        const how = document.createElement("span");
        how.className = "how";
        how.textContent = line.how;
        bubble.appendChild(how);
      }
      bubble.append(line.text);
      log.appendChild(bubble);
    }
    // John working on an answer shows under the last line
    if (page.john === "thinking") {
      const thinking = document.createElement("div");
      thinking.className = "msg state";
      thinking.textContent = "John is thinking…";
      log.appendChild(thinking);
    }
    log.scrollTop = log.scrollHeight;
  }
  document.getElementById("johnDot").className = `dot ${page.john}`;
  document.getElementById("johnState").textContent = STATES[page.john] || "Ready";
  const handsFree = document.getElementById("handsFree");
  handsFree.disabled = !page.ears_ready;
  handsFree.setAttribute("aria-pressed", page.hands_free);
  document.getElementById("handsFreeText").textContent = page.ears_ready ? "“Hey John”" : "“Hey John” loading…";
  document.getElementById("talk").disabled = !page.ears_ready;
  document.querySelectorAll("[data-weather]").forEach((button) =>
    button.setAttribute("aria-pressed", button.dataset.weather === page.weather));
  showTime();
}

// Take a new page state (from the feed or an answer) and draw it
function take(state) {
  // A missing answer changes nothing
  if (!state) return;
  const thinkingChanged = (state.john === "thinking") !== (page.john === "thinking");
  page = state;
  // The thinking line comes and goes with John's state
  if (thinkingChanged) shownChat = "";
  render();
}

// Press or let go of hold-to-talk
async function setHolding(down) {
  // Only a change is sent
  if (down === holding || (down && !page.ears_ready)) return;
  holding = down;
  const talk = document.getElementById("talk");
  talk.classList.toggle("on", down);
  talk.textContent = down ? "🎤 Listening…" : "🎤 Hold to talk";
  await post("/demo/hold", {down});
}

// Make the preset and weather buttons
function makeButtons() {
  // A button for each preset time
  for (const [name, time] of PRESETS) {
    const button = document.createElement("button");
    button.className = "chip";
    button.textContent = name;
    button.onclick = async () => take(await post("/demo/state", {time}));
    document.getElementById("presets").appendChild(button);
  }
  // A button for each weather
  for (const [key, name] of WEATHERS) {
    const button = document.createElement("button");
    button.className = "chip";
    button.textContent = name;
    button.dataset.weather = key;
    button.onclick = async () => take(await post("/demo/state", {weather: key}));
    document.getElementById("weathers").appendChild(button);
  }
}

// Fit the 800x480 wall into its frame
function fitWall() {
  const frame = document.getElementById("wallFrame");
  document.getElementById("wall").style.transform = `scale(${frame.clientWidth / 800})`;
}

// Hook up the chat, the hold button, the space bar, the slider and the switch
function wire() {
  document.getElementById("compose").onsubmit = async (event) => {
    event.preventDefault();
    const input = document.getElementById("say");
    const text = input.value.trim();
    // Only something typed is sent
    if (text) {
      input.value = "";
      await post("/demo/ask", {text});
    }
  };
  const talk = document.getElementById("talk");
  talk.addEventListener("pointerdown", (event) => { event.preventDefault(); setHolding(true); });
  talk.addEventListener("pointerup", () => setHolding(false));
  talk.addEventListener("pointerleave", () => setHolding(false));
  talk.addEventListener("pointercancel", () => setHolding(false));
  // The space bar works as the talk button, except while typing
  document.addEventListener("keydown", (event) => {
    // Space outside the text box, not a repeat
    if (event.code === "Space" && document.activeElement.id !== "say" && !event.repeat) {
      event.preventDefault();
      setHolding(true);
    }
  });
  document.addEventListener("keyup", (event) => {
    // Letting go of space ends it
    if (event.code === "Space" && holding) {
      event.preventDefault();
      setHolding(false);
    }
  });
  const range = document.getElementById("timeRange");
  range.addEventListener("input", () => {
    sliding = true;
    document.getElementById("readout").textContent = clockText(new Date(`2000-01-01T${sliderTime()}`));
  });
  range.addEventListener("change", async () => {
    sliding = false;
    take(await post("/demo/state", {time: sliderTime()}));
  });
  document.getElementById("handsFree").onclick = async () =>
    take(await post("/demo/state", {hands_free: !page.hands_free}));
  window.addEventListener("resize", fitWall);
}

// Follow Nestor's live feed, reconnecting by itself if Nestor restarts
function listen() {
  const feed = new EventSource("/demo/events");
  feed.addEventListener("demo", (event) => take(JSON.parse(event.data)));
}
makeButtons();
wire();
fitWall();
render();
listen();
setInterval(showTime, 1000);

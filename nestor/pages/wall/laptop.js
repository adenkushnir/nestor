// The toy laptop on the grass by the big tree on the wall's home screen: it's lit like the scene, a JSON logo bounces
// around its screen and changes colour at every edge, and a tap on it opens John's gaming loft (gaming.js). It loads
// before the scene, which moves the logo with its own frames and tells it when the light changes.
const LAPTOP_COLOURS = ["#36e7ff", "#ff4fd8", "#ffe14f", "#6bff6b", "#ff7a3d", "#9d7bff", "#ffffff"];
const LAPTOP_SPEED = [27.5, 20];  // How fast the logo goes across and down, in px of the laptop's flat screen a second
const LAPTOP_ROOM = [108, 78];  // How far it can go: the flat screen is 160 x 100 and the logo 52 x 22
const LAPTOP_LONGEST_STEP = 0.2;  // seconds; after a rest (the office, the night clock) it goes on from where it was
const LAPTOP_FOOT = 0.88;  // It stands this far down its picture (the rest is its shadow)
const LAPTOP_FINGER = 8;  // px around the laptop that still count as a tap on it
const LAPTOP_COVERS = ".glass, .gelcard, .cardbox, .studycard";  // What may lie over it, and keeps its own taps
const laptop = {box: null, x: 20, y: 14, across: 1, down: 1, colour: 0, movedAt: 0};
let placesLoading = null;

// Where the gaming pictures' parts sit (gaming.json), fetched once for the laptop and the loft; a failed fetch is
// tried again the next time somebody asks
function gamingPlaces() {
  // Not asked for yet, or it failed
  if (!placesLoading) {
    placesLoading = fetch("screen/img/gaming/gaming.json", {signal: AbortSignal.timeout(10000)}).then((reply) => {
      // Only the real file will do
      if (!reply.ok) {
        throw new Error(`gaming.json: ${reply.status}`);
      }
      return reply.json();
    }).catch((error) => {
      placesLoading = null;
      throw error;
    });
  }
  return placesLoading;
}

// Build the laptop at its place on the home picture: its shadow and itself twice (the light it's leaving, and the one
// fading in over it) and the flat screen the logo bounces in, bent onto its lid. Without its places there's no laptop.
async function buildLaptop() {
  // The wall is fine without it
  try {
    const {place: [left, top, width, height], transform, scale, picture} = (await gamingPlaces()).laptop;
    const shrink = 800 / picture[0];  // the home pictures are drawn 800 px wide, 28 px above the top
    const layer = (id) => `<div class="llight" id="${id}"><img alt=""><img alt=""></div>`;
    const holder = document.getElementById("laptop");
    const small = shrink * scale;
    const box = [left * shrink + width * (shrink - small) / 2,  // smaller around where it stands on the grass
      top * shrink - 28 + LAPTOP_FOOT * height * (shrink - small), width * small, height * small];
    holder.style.cssText = `left:${box[0]}px;top:${box[1]}px;width:${width}px;height:${height}px;` +
      `transform:scale(${small})`;
    holder.innerHTML = layer("laptopFrom") + layer("laptopTo") +
      `<div class="lscreen" style="transform:${transform}"><b id="laptopLogo">JSON</b></div>`;
    laptop.box = box;
    showLaptop();
  } catch (error) {
    laptop.box = null;
  }
}

// Light the laptop like the scene: the earlier light's picture, with the later one over it as far as the fade has gone
// (the lite look swaps halfway)
function showLaptop() {
  // Not built (yet)
  if (!laptop.box) {
    return;
  }

  // Each of the two, only when its light is another one
  for (const [id, lightName] of [["laptopFrom", wall.lite ? light.name : light.from], ["laptopTo", light.to]]) {
    const layer = document.getElementById(id);

    // Its shadow and itself
    if (layer.dataset.light !== lightName) {
      layer.dataset.light = lightName;
      layer.children[0].src = `screen/img/gaming/laptop-${lightName}-shadow.webp`;
      layer.children[1].src = `screen/img/gaming/laptop-${lightName}.webp`;
    }
  }
  document.getElementById("laptopTo").style.opacity = wall.lite ? "0" : String(light.mix);
}

// Move the logo on (called with each of the scene's frames, so it rests when the scene does): it turns back at the
// screen's edges, in the next colour
function moveLaptopLogo(now) {
  // Not built (yet)
  if (!laptop.box) {
    return;
  }
  const seconds = Math.min(LAPTOP_LONGEST_STEP, (now - laptop.movedAt) / 1000);
  const logo = document.getElementById("laptopLogo");
  laptop.movedAt = now;
  laptop.x += laptop.across * LAPTOP_SPEED[0] * seconds;
  laptop.y += laptop.down * LAPTOP_SPEED[1] * seconds;
  const turnsAcross = laptop.x <= 0 || laptop.x >= LAPTOP_ROOM[0];
  const turnsDown = laptop.y <= 0 || laptop.y >= LAPTOP_ROOM[1];

  // The left or right edge
  if (turnsAcross) {
    laptop.across = laptop.x <= 0 ? 1 : -1;
    laptop.x = Math.min(LAPTOP_ROOM[0], Math.max(0, laptop.x));
  }

  // The top or bottom edge
  if (turnsDown) {
    laptop.down = laptop.y <= 0 ? 1 : -1;
    laptop.y = Math.min(LAPTOP_ROOM[1], Math.max(0, laptop.y));
  }

  // Any edge brings the next colour
  if (turnsAcross || turnsDown) {
    laptop.colour = (laptop.colour + 1) % LAPTOP_COLOURS.length;
    logo.style.color = LAPTOP_COLOURS[laptop.colour];
  }
  logo.style.transform = `translate(${laptop.x.toFixed(1)}px, ${laptop.y.toFixed(1)}px)`;
}

// Return true if a tap landed on the laptop (with a little room for a finger), and not on a card that covers it
function overLaptop(event) {
  // No laptop on the wall now
  if (!laptop.box || wall.night || event.target.closest(LAPTOP_COVERS)) {
    return false;
  }
  const screen = document.getElementById("screen").getBoundingClientRect();
  const x = (event.clientX - screen.left) / screenScale;
  const y = (event.clientY - screen.top) / screenScale;
  const [left, top, width, height] = laptop.box;
  return x >= left - LAPTOP_FINGER && x <= left + width + LAPTOP_FINGER && y >= top - LAPTOP_FINGER &&
    y <= top + height + LAPTOP_FINGER;
}

// Baked frost for the wall's glass panels: a blurred copy of the scene, made once when the light or weather changes,
// sits behind each panel, so they look frosted without the browser blurring them every frame (too slow on the board)
const FROST_BLUR = 18;  // px, the same as the panels' old live blur
const FROST_PAD = 48;  // px of picture stretched past each edge, so the blur doesn't fade out at the wall's edges
const FROST_STEP = 0.02;  // A change in the light's fade or the late-night dim smaller than this keeps the copy
const FROST_PANELS = ".glass, .cardbox";  // every panel that may show the frost (the styles say which do)
const frostPictures = {};  // picture file -> its loaded Image, or a promise while it loads
let frostKey = "";
let frostPlacing = false;

// Load a scene picture once
function frostPicture(file) {
  // Not asked for yet
  if (!frostPictures[file]) {
    frostPictures[file] = new Promise((resolve) => {
      const picture = new Image();
      picture.onload = () => resolve(picture);
      picture.onerror = () => resolve(null);
      picture.src = file;
    });
  }
  return frostPictures[file];
}

// The picture file in a scene layer's background ("" when it has none)
function frostFile(layer) {
  const found = /url\(["']?([^"')]+)["']?\)/.exec(layer.style.backgroundImage || "");
  return found ? found[1] : "";
}

// Draw the scene as the panels see it (the earlier light, the later one faded in, the veil and the late-night dim) on
// an 800 x 500 canvas, with its edges stretched out by FROST_PAD
function frostScene(from, to, mix, late) {
  const canvas = document.createElement("canvas");
  canvas.width = 800 + 2 * FROST_PAD;
  canvas.height = 500 + 2 * FROST_PAD;
  const pen = canvas.getContext("2d");

  // Each picture is drawn as the scene shows it: 800 px wide, 28 px above the top
  for (const [picture, alpha] of [[from, 1], [to, mix]]) {
    // A picture that didn't load, or a fade that hasn't started, adds nothing
    if (!picture || alpha <= 0) {
      continue;
    }
    const height = picture.naturalHeight * 800 / picture.naturalWidth;
    pen.globalAlpha = alpha;
    pen.drawImage(picture, 0, 0, canvas.width, canvas.height);  // the stretched edges, under the real picture
    pen.drawImage(picture, FROST_PAD, FROST_PAD - 28, 800, height);
  }
  pen.globalAlpha = 1;
  pen.fillStyle = `rgba(0, 0, 0, ${1 - 0.88 * (1 - 0.3 * late)})`;  // the veil (12%) and the late-night dim together
  pen.fillRect(0, 0, canvas.width, canvas.height);
  return canvas;
}

// Make the blurred copy for the scene now and hand it to the panels (only when the picture, its fade or the dim moved)
async function bakeFrost() {
  const fromFile = frostFile(document.getElementById("scene"));
  const toFile = frostFile(document.getElementById("sceneTop"));
  const top = document.getElementById("sceneTop");
  const mix = Math.round((wall.lite ? 0 : Number(top.style.opacity || 0)) / FROST_STEP) * FROST_STEP;
  const late = Math.round(light.late / FROST_STEP) * FROST_STEP;
  const key = `${fromFile}|${toFile}|${mix}|${late}`;

  // Nothing new to bake, or no scene yet
  if (key === frostKey || !fromFile) {
    return;
  }
  frostKey = key;
  const [from, to] = await Promise.all([frostPicture(fromFile), toFile ? frostPicture(toFile) : null]);

  // A newer scene was asked for while the pictures loaded
  if (key !== frostKey) {
    return;
  }
  const blurred = document.createElement("canvas");
  blurred.width = 800;
  blurred.height = 500;
  const pen = blurred.getContext("2d");
  pen.filter = `blur(${FROST_BLUR}px)`;
  pen.drawImage(frostScene(from, to, mix, light.late), -FROST_PAD, -FROST_PAD);
  blurred.toBlob((blob) => {
    // Only the newest copy is used, and the old one is let go
    if (!blob || key !== frostKey) {
      return;
    }
    const screen = document.getElementById("screen");
    const old = screen.dataset.frost;
    screen.dataset.frost = URL.createObjectURL(blob);
    screen.style.setProperty("--frost", `url("${screen.dataset.frost}")`);

    // The previous copy's memory goes once the new one shows
    if (old) {
      setTimeout(() => URL.revokeObjectURL(old), 1000);
    }
  }, "image/jpeg", 0.92);
}

// Line each panel's copy of the frost up with the scene behind it (its place on the wall; slides and zooms carry the
// frost along with the panel)
function placeFrost() {
  const screen = document.getElementById("screen");

  // Every panel that shows the frost
  for (const panel of screen.querySelectorAll(FROST_PANELS)) {
    let left = 0;
    let top = 0;

    // Add up the offsets out to the wall itself
    for (let step = panel; step && step !== screen; step = step.offsetParent) {
      left += step.offsetLeft + (step === panel ? 0 : step.clientLeft);
      top += step.offsetTop + (step === panel ? 0 : step.clientTop);
    }
    const at = `${-left - panel.clientLeft}px ${-top - panel.clientTop}px`;

    // Only a move is written
    if (panel.dataset.frostAt !== at) {
      panel.dataset.frostAt = at;
      panel.style.setProperty("--frost-at", at);
    }
  }
}


// Start: bake whenever a scene layer changes, place the panels whenever the wall's content changes
function startFrost() {
  const sceneWatch = new MutationObserver(() => bakeFrost());

  // The two layers the panels' copy is made from
  for (const id of ["scene", "sceneTop"]) {
    sceneWatch.observe(document.getElementById(id), {attributes: true, attributeFilter: ["style"]});
  }
  new MutationObserver(() => {
    // One placing on the next frame for everything that changed in this one
    if (!frostPlacing) {
      frostPlacing = true;
      requestAnimationFrame(() => {
        frostPlacing = false;
        placeFrost();
      });
    }
  }).observe(document.getElementById("screen"), {childList: true, subtree: true});
  setInterval(placeFrost, 2000);  // a panel that grew with its text, without a new element
  bakeFrost();
}
startFrost();

// Grows the wall to fill its window, keeping its 800 x 500 shape, and shows the mouse pointer when opened from the PC
const SCREEN_WIDTH = 800;  // The wall's own size: the 10.1-inch screen's shape (1280 x 800 is 1.6 times this)
const SCREEN_HEIGHT = 500;
let screenScale = 1;  // How much bigger than 800 x 500 the wall is drawn now (1.6 on the 10.1-inch screen)

// Scale the wall to the window and centre it (black bars where the window's shape differs)
function fitScreen() {
  const screen = document.getElementById("screen");
  screenScale = Math.min(window.innerWidth / SCREEN_WIDTH, window.innerHeight / SCREEN_HEIGHT);
  const left = (window.innerWidth - SCREEN_WIDTH * screenScale) / 2;
  const top = (window.innerHeight - SCREEN_HEIGHT * screenScale) / 2;
  screen.style.transform = screenScale === 1 ? "" : `translate(${left}px, ${top}px) scale(${screenScale})`;
}

// Opened from the PC (?pc in the address): show the mouse pointer
if (new URLSearchParams(location.search).has("pc")) {
  document.documentElement.classList.add("pc");
}
fitScreen();
window.addEventListener("resize", fitScreen);

// The laptop demo's clock for the wall page: the page's Date runs at the demo's time (set on the demo page), and the
// scene and cards update as soon as the time or weather is changed there. Does nothing outside the demo.
(function () {
  const RealDate = Date;
  let offset = 0;
  let weather = "";

  // Read the demo's state now, before the wall's scripts start (only the demo has /demo/state)
  try {
    const request = new XMLHttpRequest();
    request.open("GET", "/demo/state", false);
    request.send();
    // Outside the demo there's no such page, and the real clock stays
    if (request.status !== 200) return;
    const reply = JSON.parse(request.responseText);
    offset = reply.offset_ms;
    weather = reply.weather;
  } catch (error) {
    return;
  }

  // Date with the demo's time: "now" is moved by the offset, any given date stays as it is
  class DemoDate extends RealDate {
    constructor(...parts) {
      // No arguments means now
      if (parts.length === 0) {
        super(RealDate.now() + offset);
      } else {
        super(...parts);
      }
    }

    static now() {
      return RealDate.now() + offset;
    }
  }
  window.Date = DemoDate;

  // Follow the demo page's changes: a new time or weather redraws the light and the cards at once
  const feed = new EventSource("/demo/events");
  feed.addEventListener("demo", (event) => {
    const reply = JSON.parse(event.data);
    const moved = Math.abs(reply.offset_ms - offset) > 2000;
    const newWeather = reply.weather !== weather;
    offset = reply.offset_ms;
    weather = reply.weather;

    // Only a real change redraws
    if (moved || newWeather) {
      // The wall's own functions, once its scripts have loaded
      if (typeof refresh === "function") refresh();
      if (typeof updateLight === "function") updateLight();
      if (typeof showClock === "function") showClock();
    }
  });
})();

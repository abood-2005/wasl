import { sellerApi } from "../api.js";

// New-order alert: while the seller site is open, on any page and even in a background tab,
// it checks for New orders every 30 seconds. A new one plays a short chime, shows a desktop
// notification when the browser allows it and the tab isn't in front, and the tab's title
// shows how many orders are New: "(3) Mooda Seller".
// The header's bell turns the sound on or off (kept in this browser). Clicking it the first
// time also asks the browser for desktop notifications.

const CHECK_MS = 30_000;
const SOUND_KEY = "mooda.newOrderSound";
const TITLE = document.title;

let known = null; // New orders already seen; null until the first check
let audio = null;
let onArrival = () => {};

function soundOn() {
  try {
    return localStorage.getItem(SOUND_KEY) !== "off";
  } catch {
    return true;
  }
}

function setSoundOn(on) {
  try {
    localStorage.setItem(SOUND_KEY, on ? "on" : "off");
  } catch {
    // Private window: the choice lasts until the page is closed.
  }
  showBell(on);
}

function showBell(on) {
  const bell = document.querySelector("#new-order-sound");
  if (!bell) return;
  bell.setAttribute("aria-pressed", String(on));
  bell.title = on ? "Sound for new orders is on" : "Sound for new orders is off";
  bell.querySelector(".bell-off-line").toggleAttribute("hidden", on);
  bell.querySelector("span").textContent = on ? "Sound on" : "Sound off";
}

// Browsers only let a page play sound once someone has clicked or typed on it since it
// opened. The sound is made ready at the first click or key press, and woken again before
// each chime, because the browser may pause it while nothing plays. Answers whether it can
// play now.
async function readyAudio() {
  try {
    if (!audio) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (!AudioContext) return false;
      if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return false;
      audio = new AudioContext();
    }
    if (audio.state !== "running") {
      // resume() never answers while the browser doesn't allow sound: give up after 2 s.
      await Promise.race([
        audio.resume(),
        new Promise((resolve) => window.setTimeout(resolve, 2000))
      ]);
    }
    return audio.state === "running";
  } catch {
    return false;
  }
}

// Two rising notes, played twice, made in the browser (no sound file). The triangle tone
// sounds fuller than a pure sine, and the limiter keeps full volume from crackling.
async function chime() {
  if (!soundOn()) return;
  if (!(await readyAudio())) {
    console.info("New-order sound not played: click anywhere on the seller site once.");
    return;
  }
  const limiter = audio.createDynamicsCompressor();
  limiter.threshold.value = -6;
  limiter.ratio.value = 12;
  limiter.connect(audio.destination);
  const start = audio.currentTime + 0.02;
  [
    [880, 0],
    [1320, 0.22],
    [880, 0.7],
    [1320, 0.92]
  ].forEach(([frequency, delay]) => {
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.type = "triangle";
    tone.frequency.value = frequency;
    volume.gain.setValueAtTime(0.0001, start + delay);
    volume.gain.exponentialRampToValueAtTime(1, start + delay + 0.02);
    volume.gain.exponentialRampToValueAtTime(0.0001, start + delay + 0.5);
    tone.connect(volume).connect(limiter);
    tone.start(start + delay);
    tone.stop(start + delay + 0.55);
  });
}

function notify(arrived) {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  if (!document.hidden) return; // the page itself shows it
  const body =
    arrived.length === 1
      ? `Order ${arrived[0]} is waiting for confirmation.`
      : `${arrived.length} orders are waiting for confirmation.`;
  try {
    const note = new Notification("New order on Mooda", { body, tag: "mooda-new-order" });
    note.onclick = () => {
      window.focus();
      document.querySelector('.nav-button[data-page="orders"]')?.click();
      note.close();
    };
  } catch {
    // Some browsers allow notifications only from a service worker: the sound still plays.
  }
}

function showCount(count, more) {
  document.title = count ? `(${count}${more ? "+" : ""}) ${TITLE}` : TITLE;
}

async function check() {
  try {
    const page = await sellerApi.request("/api/store/orders?status=New", { background: true });
    if (!Array.isArray(page?.items)) return;
    const references = page.items.map((order) => order.reference);
    showCount(references.length, page.nextOffset != null);
    if (known) {
      const arrived = references.filter((reference) => !known.has(reference));
      if (arrived.length) {
        chime();
        notify(arrived);
        onArrival();
      }
    }
    known = new Set(references);
  } catch {
    // No answer this time (offline, for example): the next check tries again.
  }
}

// whenArrived: called after a new order arrives, to refresh what the page shows.
export function startNewOrderAlerts({ whenArrived } = {}) {
  onArrival = whenArrived ?? onArrival;
  showBell(soundOn());
  for (const event of ["pointerdown", "keydown"]) {
    document.addEventListener(event, readyAudio, { capture: true, passive: true });
  }
  document.querySelector("#new-order-sound")?.addEventListener("click", () => {
    const on = !soundOn();
    setSoundOn(on);
    if (on) chime();
    else readyAudio();
    if ("Notification" in window && Notification.permission === "default") {
      Notification.requestPermission().catch(() => {});
    }
  });
  check();
  window.setInterval(check, CHECK_MS);
}

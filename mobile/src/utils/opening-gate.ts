// What the opening screen waits for before it fades into the app:
// the things saved on the phone (cart, favorites, sign-in, settings…) and Home's first products.
// The opening screen also has its own shortest and longest time, so it never flashes or gets stuck.

// Home's first page counts as one from the start, because Home asks for it a moment after the app opens.
let pending = 1;
let homeReady = false;
// The opening screen has faded away and the app can be seen.
let openingShown = false;
const listeners = new Set<() => void>();

function changed() {
  listeners.forEach((listener) => listener());
}

// Something the app is loading as it opens. Call the returned function once it has finished (or failed).
export function holdOpening(): () => void {
  pending += 1;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    pending -= 1;
    changed();
  };
}

// Home's first products arrived (or failed to). Only the first call counts.
export function markHomeReady() {
  if (homeReady) return;
  homeReady = true;
  pending -= 1;
  changed();
}

// Called by the opening screen once it has faded away.
export function markOpeningShown() {
  openingShown = true;
  changed();
}

export function isOpeningShown() {
  return openingShown;
}

export function isOpeningReady() {
  return pending === 0;
}

// Calls `listener` whenever something finishes. Returns a function that stops listening.
export function onOpeningChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
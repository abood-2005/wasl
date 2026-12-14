// The Mooda announcement whose tap opened this app visit, sent with each order placed in it
// (orders-api.ts) for the admin's Announcement results. Kept only in memory: closing the app
// ends the visit; and at most VISIT_MS after the tap.
const VISIT_MS = 2 * 60 * 60 * 1000;

let tapped: { id: number; at: number } | null = null;

export function rememberAnnouncementTap(id: number) {
  tapped = { id, at: Date.now() };
}

export function announcementOfThisVisit(): number | undefined {
  if (tapped && Date.now() - tapped.at <= VISIT_MS) return tapped.id;
  tapped = null;
  return undefined;
}

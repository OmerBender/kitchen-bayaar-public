/**
 * Tracks when the person last touched the screen, so the HTTP client can tell the server which
 * requests are real activity and which are automatic refreshes of an unattended screen.
 *
 * A normal login ends after a period of inactivity. Lists and open orders poll the server every
 * few seconds, and without this a forgotten tablet would keep its session alive forever. GET
 * requests made while nobody has interacted for `IDLE_AFTER_MS` are sent with `X-Background: 1`;
 * the server serves them but does not count them as activity (backend: app/api/deps.py).
 * The header can only shorten a session, never extend one, so nothing here is security-relevant.
 */
export const IDLE_AFTER_MS = 60_000;

let lastActivity = Date.now();
let installed = false;

function touch() {
  lastActivity = Date.now();
}

/** Start listening for user input (idempotent; safe to call from the client constructor). */
export function trackActivity(target: Window | undefined = typeof window === "undefined" ? undefined : window): void {
  if (installed || !target) return;
  installed = true;
  for (const type of ["pointerdown", "keydown", "touchstart", "wheel", "focus"]) {
    target.addEventListener(type, touch, { passive: true, capture: true });
  }
  target.document.addEventListener("visibilitychange", () => {
    if (target.document.visibilityState === "visible") touch();
  });
}

/** True when the person interacted with the page recently. */
export function isUserActive(now: number = Date.now()): boolean {
  return now - lastActivity < IDLE_AFTER_MS;
}

/** Test helper. */
export function _setLastActivity(ts: number): void {
  lastActivity = ts;
}

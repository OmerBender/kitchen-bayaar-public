"""Login rate limiter, keyed per username and per client IP, with escalating lockouts.

Behaviour (defaults: 5 attempts, 300 s window, 900 s maximum lockout):
  * failures are counted per key inside a sliding window;
  * the `max_attempts`-th failure locks the key for the window length;
  * each further lockout that follows within `max_lockout_seconds` of the previous one doubles
    the wait (300 s, 600 s, 900 s, 900 s, ...), capped at `max_lockout_seconds`;
  * a key that stays quiet for `max_lockout_seconds` after its lockout ended starts over;
  * a successful login resets the key completely.
Attempts made *during* a lockout are rejected before the password is checked and are not
counted (the limiter ignores them too), so hammering a locked account cannot extend its lockout.

Why this matters: the product allows simple, memorable passwords, so the online guessing budget
(a handful of attempts, then minutes of waiting, per account and per address) is the main
defence against guessing. Offline attacks are not a concern: only Argon2id hashes are stored.

In-memory: adequate for the single-process deployment (WEB_CONCURRENCY=1). If the API is ever
run as several processes, replace the store with the database or Redis (the interface stays).
"""

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

# When the tables grow past this many keys (many distinct attacking addresses), expired
# entries are swept so memory stays bounded.
SWEEP_THRESHOLD = 10_000


@dataclass
class _Lockout:
    until: float
    strikes: int


class LoginRateLimiter:
    def __init__(
        self,
        max_attempts: int,
        window_seconds: int,
        max_lockout_seconds: int | None = None,
        clock=time.monotonic,
    ):
        self.max_attempts = max(1, max_attempts)
        self.window = window_seconds
        self.max_lockout = max(max_lockout_seconds or window_seconds, window_seconds)
        self._clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lockouts: dict[str, _Lockout] = {}
        self._lock = threading.Lock()

    # --- queries -----------------------------------------------------------------

    def retry_after(self, *keys: str) -> int:
        """Seconds the caller must wait, or 0 if an attempt is allowed right now."""
        now = self._clock()
        with self._lock:
            waits = []
            for key in keys:
                lock = self._lockouts.get(key)
                if lock is not None and lock.until > now:
                    waits.append(int(lock.until - now) + 1)
            return max(waits, default=0)

    def lockout_seconds(self, strikes: int) -> int:
        """Length of the `strikes`-th consecutive lockout."""
        return int(min(self.window * 2 ** max(strikes - 1, 0), self.max_lockout))

    # --- updates -----------------------------------------------------------------

    def record_failure(self, *keys: str) -> None:
        now = self._clock()
        with self._lock:
            if len(self._failures) + len(self._lockouts) > SWEEP_THRESHOLD:
                self._sweep(now)
            for key in keys:
                lock = self._lockouts.get(key)
                if lock is not None and lock.until > now:
                    # Already locked: the attempt was rejected without a password check, and
                    # counting it would let a hammering client extend its own lockout.
                    continue
                q = self._prune(key, now)
                q.append(now)
                if len(q) < self.max_attempts:
                    continue
                previous = self._lockouts.get(key)
                strikes = 1
                if previous is not None and now - previous.until <= self.max_lockout:
                    strikes = previous.strikes + 1
                self._lockouts[key] = _Lockout(until=now + self.lockout_seconds(strikes), strikes=strikes)
                self._failures.pop(key, None)

    def reset(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)
                self._lockouts.pop(key, None)

    # --- housekeeping ------------------------------------------------------------

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and now - q[0] >= self.window:
            q.popleft()
        return q

    def _sweep(self, now: float) -> None:
        for key in [k for k, q in self._failures.items() if not q or now - q[-1] >= self.window]:
            self._failures.pop(key, None)
        for key in [k for k, lock in self._lockouts.items() if now - lock.until > self.max_lockout]:
            self._lockouts.pop(key, None)

"""Login rate limiter: escalating lockouts per key (username / client address), fake clock."""

from app.services.rate_limit import SWEEP_THRESHOLD, LoginRateLimiter


class Clock:
    def __init__(self, t: float = 1_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def make(max_attempts=5, window=300, max_lockout=900):
    clock = Clock()
    return LoginRateLimiter(max_attempts, window, max_lockout, clock=clock), clock


def fail_n(limiter, n, *keys):
    for _ in range(n):
        limiter.record_failure(*keys)


def test_attempts_below_the_budget_are_allowed():
    limiter, _ = make()
    fail_n(limiter, 4, "user:rosh")
    assert limiter.retry_after("user:rosh") == 0


def test_budget_exhausted_locks_for_the_window():
    limiter, clock = make()
    fail_n(limiter, 5, "user:rosh")
    assert 299 <= limiter.retry_after("user:rosh") <= 301
    clock.advance(299)
    assert limiter.retry_after("user:rosh") >= 1
    clock.advance(2)
    assert limiter.retry_after("user:rosh") == 0


def test_lockouts_escalate_and_are_capped():
    limiter, clock = make()
    fail_n(limiter, 5, "user:rosh")
    first = limiter.retry_after("user:rosh")
    clock.advance(first)
    fail_n(limiter, 5, "user:rosh")  # straight back at it
    second = limiter.retry_after("user:rosh")
    clock.advance(second)
    fail_n(limiter, 5, "user:rosh")
    third = limiter.retry_after("user:rosh")
    clock.advance(third)
    fail_n(limiter, 5, "user:rosh")
    fourth = limiter.retry_after("user:rosh")
    assert (first, second, third, fourth) == (301, 601, 901, 901)  # 300, 600, 900 (cap), 900


def test_quiet_period_after_a_lockout_starts_over():
    limiter, clock = make()
    fail_n(limiter, 5, "user:rosh")
    clock.advance(301 + 900 + 1)  # lockout over, then quiet for max_lockout
    fail_n(limiter, 5, "user:rosh")
    assert limiter.retry_after("user:rosh") == 301  # not escalated


def test_attempts_during_a_lockout_do_not_extend_it():
    limiter, clock = make()
    fail_n(limiter, 5, "user:rosh")
    until = limiter.retry_after("user:rosh")
    clock.advance(100)
    # A caller that ignores the 429 and keeps posting: the service rejects before checking the
    # password and never records these, but even if it did the lockout must not grow.
    fail_n(limiter, 50, "user:rosh")
    assert limiter.retry_after("user:rosh") <= until - 100 + 1


def test_failures_older_than_the_window_are_forgotten():
    limiter, clock = make()
    fail_n(limiter, 4, "user:rosh")
    clock.advance(301)
    fail_n(limiter, 4, "user:rosh")
    assert limiter.retry_after("user:rosh") == 0  # 4 recent failures, not 8


def test_keys_are_independent_and_the_worst_wait_wins():
    limiter, _ = make()
    fail_n(limiter, 5, "ip:10.0.0.1")
    assert limiter.retry_after("user:rosh") == 0
    assert limiter.retry_after("user:rosh", "ip:10.0.0.1") >= 300
    # per-username lockout protects the account from a distributed guesser...
    fail_n(limiter, 5, "user:ramat")
    assert limiter.retry_after("user:ramat", "ip:10.0.0.9") >= 300
    # ...and the per-address lockout stops one address from trying many names
    assert limiter.retry_after("user:someone-else", "ip:10.0.0.1") >= 300


def test_success_resets_failures_and_lockout_history():
    limiter, clock = make()
    fail_n(limiter, 5, "user:rosh", "ip:1.1.1.1")
    clock.advance(301)
    limiter.reset("user:rosh", "ip:1.1.1.1")
    fail_n(limiter, 4, "user:rosh", "ip:1.1.1.1")
    assert limiter.retry_after("user:rosh", "ip:1.1.1.1") == 0
    limiter.record_failure("user:rosh", "ip:1.1.1.1")
    assert limiter.retry_after("user:rosh") == 301  # first strike again, not the second


def test_lockout_length_formula():
    limiter, _ = make(window=300, max_lockout=900)
    assert [limiter.lockout_seconds(n) for n in (1, 2, 3, 4, 10)] == [300, 600, 900, 900, 900]
    short, _ = make(window=60, max_lockout=10)  # a cap below the window is lifted to the window
    assert short.lockout_seconds(3) == 60


def test_memory_stays_bounded_under_many_distinct_keys():
    limiter, clock = make()
    for i in range(SWEEP_THRESHOLD + 10):
        limiter.record_failure(f"ip:10.{i // 65536}.{(i // 256) % 256}.{i % 256}")
    clock.advance(301)
    limiter.record_failure("ip:trigger")  # a failure after the window sweeps the stale keys
    assert len(limiter._failures) < 100

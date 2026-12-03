"""Password policy for the three staff accounts.

Product decision (2026-11-02): passwords may be simple and memorable; long random strings are
not required. The policy therefore only blocks what an online guesser would try first, and the
real protection against guessing is the login rate limiter with escalating lockouts
(app/services/rate_limit.py). One policy, used everywhere a password is set: the seed, the
kitchen's user-management screen and the `python -m app.accounts` command on the server.

Rules (every message is Hebrew, shown as-is to the kitchen manager):
  * at least PASSWORD_MIN_LENGTH characters (default 8, configurable, never below 6);
  * at most 128 characters (Argon2 would accept more; this bounds the hashing cost);
  * no leading/trailing whitespace (almost always a typo, and invisible in the UI);
  * must not contain the account's username;
  * not a very common password, a keyboard walk, a run of one character or a plain sequence
    (compared case-insensitively, also after removing trailing digits/punctuation, so
    "Password2026!" is still "password");
  * at least three different characters.
"""

import re
from dataclasses import dataclass

MAX_LENGTH = 128
ABSOLUTE_MIN_LENGTH = 6

# Most-guessed passwords plus words an attacker would try against this specific system.
# Compared after normalisation (lower-case, trailing digits/punctuation stripped).
COMMON_PASSWORDS = frozenset(
    {
        "password", "passw0rd", "pass", "pa55word", "letmein", "welcome", "admin", "administrator",
        "root", "user", "guest", "login", "test", "demo", "default", "changeme", "change_me",
        "secret", "qwerty", "qwertyuiop", "asdf", "asdfgh", "asdfghjkl", "zxcvbn", "zxcvbnm",
        "1q2w3e", "1q2w3e4r", "q1w2e3", "abc", "abcd", "abcdef", "iloveyou", "monkey", "dragon",
        "master", "sunshine", "princess", "football", "baseball", "shadow", "superman", "batman",
        "hello", "hola", "shalom", "israel", "telaviv",
        # this system's own vocabulary
        "kitchen", "matbach", "mitbach", "branch", "snif", "order", "orders", "hazmana",
        "sandwich", "salad", "sisma", "sissma",
        # Hebrew words typed in Hebrew
        "סיסמה", "סיסמא", "מטבח", "סניף", "הזמנה", "שלום",
    }
)

KEYBOARD_ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm", "abcdefghijklmnopqrstuvwxyz")


@dataclass(frozen=True)
class PasswordProblem:
    code: str
    message: str  # Hebrew, user-facing


class PasswordPolicyError(ValueError):
    """The password breaks the policy. `problems` are Hebrew messages; never the password."""

    def __init__(self, problems: list[PasswordProblem]):
        super().__init__("; ".join(p.code for p in problems))
        self.problems = problems

    @property
    def message(self) -> str:
        return " ".join(p.message for p in self.problems)


def _normalise(password: str) -> set[str]:
    """Forms compared against the common list: lower-case, surrounding whitespace removed, and
    once more with trailing digits/punctuation removed ("Password2026!" -> "password")."""
    folded = password.casefold().strip()
    stripped = re.sub(r"[\d\W_]+$", "", folded)
    return {folded, stripped} - {""}


def _is_sequence(value: str) -> bool:
    """A straight walk along a keyboard row or the alphabet/digits, forwards or backwards."""
    if len(value) < 4:
        return False
    for row in KEYBOARD_ROWS:
        if value in row or value in row[::-1]:
            return True
    return False


def check_password(password: str, *, username: str | None = None, min_length: int) -> list[PasswordProblem]:
    """Return the list of policy violations (empty = acceptable). Never logs or echoes the password."""
    min_length = max(min_length, ABSOLUTE_MIN_LENGTH)
    problems: list[PasswordProblem] = []
    if len(password) < min_length:
        problems.append(PasswordProblem("too_short", f"הסיסמה חייבת להכיל לפחות {min_length} תווים."))
    if len(password) > MAX_LENGTH:
        problems.append(PasswordProblem("too_long", f"הסיסמה ארוכה מדי (עד {MAX_LENGTH} תווים)."))
    if password != password.strip():
        problems.append(PasswordProblem("whitespace", "הסיסמה לא יכולה להתחיל או להסתיים ברווח."))
    if username and len(username.strip()) >= 3 and username.strip().casefold() in password.casefold():
        problems.append(PasswordProblem("contains_username", "הסיסמה לא יכולה להכיל את שם המשתמש."))
    forms = _normalise(password)
    if forms & COMMON_PASSWORDS or any(_is_sequence(f) for f in forms):
        problems.append(PasswordProblem("too_common", "הסיסמה נפוצה מדי וקלה לניחוש, יש לבחור סיסמה אחרת."))
    elif len(set(password)) < 3:
        problems.append(PasswordProblem("too_common", "הסיסמה נפוצה מדי וקלה לניחוש, יש לבחור סיסמה אחרת."))
    return problems


def validate_password(password: str, *, username: str | None = None, min_length: int) -> None:
    """Raise PasswordPolicyError when the password is not acceptable."""
    problems = check_password(password, username=username, min_length=min_length)
    if problems:
        raise PasswordPolicyError(problems)


def policy_hint(min_length: int) -> str:
    """One Hebrew sentence for forms and CLI prompts."""
    return (
        f"לפחות {max(min_length, ABSOLUTE_MIN_LENGTH)} תווים, לא שם המשתמש ולא סיסמה נפוצה "
        "(כמו 123456 או password). מותר להשתמש בסיסמה פשוטה שקל לזכור."
    )

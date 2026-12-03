"""Password policy (app/core/passwords.py): simple passwords allowed, the obvious guesses not."""

import pytest

from app.core.passwords import (
    ABSOLUTE_MIN_LENGTH,
    MAX_LENGTH,
    PasswordPolicyError,
    check_password,
    policy_hint,
    validate_password,
)


def codes(password: str, *, username: str | None = None, min_length: int = 8) -> set[str]:
    return {p.code for p in check_password(password, username=username, min_length=min_length)}


@pytest.mark.parametrize(
    "password",
    [
        "maple-tree-01",  # simple, memorable, allowed
        "river-stone-02",
        "cloud-lamp-03",
        "Tuna-Salad",
        "12 שקל ללחמניה",  # Hebrew with spaces inside is fine
        "a1b2c3d4",
        "lahmania!",
    ],
)
def test_simple_memorable_passwords_are_accepted(password):
    assert codes(password, username="kitchen") == set()
    validate_password(password, username="kitchen", min_length=8)  # does not raise


@pytest.mark.parametrize(
    "password, expected",
    [
        ("short1", {"too_short"}),  # 6 < 8
        ("Ab1" * 43, {"too_long"}),  # 129 characters
        (" maple-tree-01", {"whitespace"}),
        ("maple-tree-01 ", {"whitespace"}),
        ("password", {"too_common"}),
        ("Password2026!", {"too_common"}),  # still "password" once the suffix is stripped
        ("PASSW0RD", {"too_common"}),
        ("12345678", {"too_common"}),  # digit run
        ("87654321", {"too_common"}),  # backwards too
        ("qwertyui", {"too_common"}),  # keyboard walk
        ("abcdefgh", {"too_common"}),  # alphabet walk
        ("aaaaaaaa", {"too_common"}),  # one character
        ("abababab", {"too_common"}),  # two characters
        ("kitchen123", {"too_common"}),  # this system's own vocabulary
        ("matbach2026", {"too_common"}),
        ("סיסמה123", {"too_common"}),
        ("letmein99", {"too_common"}),
    ],
)
def test_obvious_guesses_are_rejected(password, expected):
    assert codes(password) == expected


def test_username_may_not_appear_in_the_password():
    assert codes("rosh-haayin1", username="rosh-haayin") == {"contains_username"}
    assert codes("ROSH-HAAYIN-x", username="rosh-haayin") == {"contains_username"}  # case-insensitive
    # ...but a password that merely shares a few letters is fine
    assert codes("haayin2026", username="rosh-haayin") == set()
    # very short usernames are not checked (they would forbid too much)
    assert codes("abroad2026", username="ab") == set()


def test_min_length_is_configurable_but_never_below_the_floor():
    assert codes("tuna12", min_length=6) == set()
    assert codes("tuna12", min_length=8) == {"too_short"}
    assert codes("tun12", min_length=1) == {"too_short"}  # floor is ABSOLUTE_MIN_LENGTH
    assert ABSOLUTE_MIN_LENGTH == 6
    assert "6" in policy_hint(1) and "10" in policy_hint(10)


def test_several_problems_are_all_reported():
    found = codes(" pass", username="kitchen")  # leading space, 5 characters, common word
    assert {"too_short", "whitespace", "too_common"} <= found


def test_error_carries_hebrew_messages_and_never_the_password():
    with pytest.raises(PasswordPolicyError) as excinfo:
        validate_password("kitchen12345", username="kitchen", min_length=8)
    err = excinfo.value
    assert "kitchen12345" not in str(err) and "kitchen12345" not in err.message
    assert "שם המשתמש" in err.message
    assert all(p.message.endswith(".") for p in err.problems)


def test_policy_hint_is_hebrew_and_mentions_simple_passwords():
    hint = policy_hint(8)
    assert "לפחות 8 תווים" in hint
    assert "פשוטה" in hint

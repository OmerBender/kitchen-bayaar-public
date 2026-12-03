"""`python -m app.accounts`: the safe way to reset a password on the server."""

import io

import pytest
from sqlalchemy import select

from app import accounts as cli
from app.core.security import verify_password
from app.models import AuthSession, User
from tests.conftest import KITCHEN_PW, ROSH_PW, login


@pytest.fixture
def cli_env(monkeypatch, session, test_settings, accounts):
    """Point the command at the test database and settings."""
    monkeypatch.setattr(cli, "get_settings", lambda: test_settings)
    monkeypatch.setattr(cli, "get_session_factory", lambda: (lambda: _NoCloseSession(session)))
    return accounts


class _NoCloseSession:
    """Context manager handing out the test session without closing it afterwards."""

    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


def run(monkeypatch, capsys, argv, stdin: str | None = None) -> tuple[int, str, str]:
    if stdin is not None:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = cli.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_set_password_from_stdin_changes_the_hash_and_ends_sessions(cli_env, client, session, monkeypatch, capsys):
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200

    code, out, err = run(monkeypatch, capsys, ["set-password", "rosh", "--password-stdin"], stdin="east-new-pass-7\n")

    assert code == 0, err
    assert "1 open session(s) ended" in out
    rosh = session.scalar(select(User).where(User.username == "rosh"))
    session.refresh(rosh)
    assert verify_password(rosh.password_hash, "east-new-pass-7") and rosh.password_changed_at is not None
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login(client, "branch", "rosh", "east-new-pass-7").status_code == 200
    assert "east-new-pass-7" not in out + err  # never echoed


def test_set_password_prompts_twice_when_interactive(cli_env, session, monkeypatch, capsys):
    answers = iter(["north-new-pass-3", "north-new-pass-3"])
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(answers))
    code, out, _ = run(monkeypatch, capsys, ["set-password", "ramat"])
    assert code == 0 and "changed" in out
    ramat = session.scalar(select(User).where(User.username == "ramat"))
    session.refresh(ramat)
    assert verify_password(ramat.password_hash, "north-new-pass-3")


def test_mismatched_repeat_changes_nothing(cli_env, session, monkeypatch, capsys):
    answers = iter(["north-new-pass-3", "north-new-pass-4"])
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(answers))
    code, _, err = run(monkeypatch, capsys, ["set-password", "ramat"])
    assert code == 1 and "do not match" in err
    ramat = session.scalar(select(User).where(User.username == "ramat"))
    session.refresh(ramat)
    assert verify_password(ramat.password_hash, cli_env["ramat"][1])


def test_weak_or_reused_password_is_rejected_by_the_same_policy(cli_env, session, monkeypatch, capsys):
    for bad, fragment in (("tiny5", "לפחות 8"), ("rosh-2026", "שם המשתמש"), (KITCHEN_PW, "משתמש אחר")):
        code, _, err = run(monkeypatch, capsys, ["set-password", "rosh", "--password-stdin"], stdin=bad + "\n")
        assert code == 1 and "password rejected" in err and fragment in err, (bad, err)
        assert bad not in err
    rosh = session.scalar(select(User).where(User.username == "rosh"))
    session.refresh(rosh)
    assert verify_password(rosh.password_hash, ROSH_PW)


def test_unknown_account_is_an_error_that_lists_the_real_ones(cli_env, monkeypatch, capsys):
    code, _, err = run(monkeypatch, capsys, ["set-password", "nobody", "--password-stdin"], stdin="whatever-9\n")
    assert code == 1 and "no account named 'nobody'" in err and "kitchen" in err


def test_no_terminal_and_no_stdin_flag_is_refused(cli_env, monkeypatch, capsys):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    code, _, err = run(monkeypatch, capsys, ["set-password", "rosh"])
    assert code == 1 and "--password-stdin" in err


def test_list_shows_accounts_without_secrets(cli_env, client, monkeypatch, capsys):
    assert login(client, "kitchen", "kitchen", KITCHEN_PW).status_code == 200
    code, out, _ = run(monkeypatch, capsys, ["list"])
    assert code == 0
    lines = out.strip().splitlines()
    assert lines[0].startswith("username") and lines[1].startswith("kitchen") and len(lines) == 4
    assert "SUPPLIER" in lines[1] and lines[1].rstrip().endswith("1")  # one open session
    assert KITCHEN_PW not in out and "argon2" not in out


def test_revoke_sessions_command(cli_env, client, session, monkeypatch, capsys):
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200
    code, out, _ = run(monkeypatch, capsys, ["revoke-sessions", "rosh"])
    assert code == 0 and "1 open session(s) of 'rosh' ended" in out
    assert client.get("/api/v1/auth/me").status_code == 401
    assert session.scalar(select(AuthSession)).revoked_at is not None
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200  # password unchanged


def test_password_is_never_accepted_on_the_command_line():
    with pytest.raises(SystemExit):
        cli.main(["set-password", "rosh", "east-new-pass-7"])

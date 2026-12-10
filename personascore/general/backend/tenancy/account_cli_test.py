"""Exercise the operator entry points without real credentials or an external identity service."""

import sys
from unittest.mock import AsyncMock

import pytest
from typer.testing import CliRunner

from personascore.general.backend import terminal_cli
from personascore.general.backend.config import Settings
from personascore.general.backend.tenancy import account_cli

pytestmark = [pytest.mark.unit]


@pytest.mark.parametrize("operation", ["create", "reset"])
def test_operator_can_set_a_confirmed_password_with_either_cli(operation, monkeypatch):
    change = AsyncMock()
    monkeypatch.setattr(account_cli, "change_password", change)
    monkeypatch.setattr(sys, "argv", ["account", operation, "user@example.test"])
    monkeypatch.setattr(account_cli.getpass, "getpass", lambda _: "example passphrase")
    account_cli.main()
    result = CliRunner().invoke(
        terminal_cli.app, ["account", operation, "user@example.test"], input="example passphrase\nexample passphrase\n"
    )
    assert result.exit_code == 0, result.output
    assert change.await_count == 2
    change.assert_awaited_with("user@example.test", "example passphrase", reset=operation == "reset")


def test_container_cli_rejects_mismatched_passwords(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["account", "create", "user@example.test"])
    prompts = iter(["first", "second"])
    monkeypatch.setattr(account_cli.getpass, "getpass", lambda _: next(prompts))
    with pytest.raises(SystemExit):
        account_cli.main()


async def test_operator_only_changes_accounts_in_local_auth_mode(monkeypatch):
    monkeypatch.setattr(account_cli, "get_settings", lambda: Settings(auth_mode="firebase"))
    with pytest.raises(ValueError, match="AUTH_MODE=password"):
        await account_cli.change_password("user@example.test", "example passphrase", reset=False)
    monkeypatch.setattr(account_cli, "get_settings", lambda: Settings(auth_mode="password"))
    store = object()
    monkeypatch.setattr(account_cli, "Store", lambda: store)
    set_password, close = AsyncMock(), AsyncMock()
    monkeypatch.setattr(account_cli, "set_password", set_password)
    monkeypatch.setattr(account_cli, "close_clients", close)
    await account_cli.change_password("user@example.test", "example passphrase", reset=True)
    set_password.assert_awaited_once_with(store, "user@example.test", "example passphrase", reset=True)
    close.assert_awaited_once()

"""First-run and recovery behavior for the hosted CLI."""

import json

import httpx
import pytest
import typer
from typer.testing import CliRunner

from pscore import remote_login
from pscore import remote_session as session
from pscore.cli import app

pytestmark = pytest.mark.component


@pytest.mark.parametrize(
    "host",
    ["https://[broken", "https://score.example.test:nope", "https://score.example.test:65536", "http://score.example.test"],
)
def test_login_rejects_invalid_origin_before_launching_browser(host, monkeypatch):
    def unexpected(*_args):
        pytest.fail("Invalid origin reached the browser")

    monkeypatch.setattr(remote_login, "authorization", unexpected)
    result = CliRunner().invoke(app, ["login", "--host", host])
    assert result.exit_code == 2, result.output
    assert "https://score.example.org" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("profile", [None, {}, {"key": 7}])
def test_status_explains_malformed_context(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("COLUMNS", "48")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ("long-configuration-directory-" * 4)))
    host = "https://score.example.test"
    with session.lock():
        session.save({"active": host, "hosts": {host: profile}})
    result = CliRunner().invoke(app, ["auth", "status"])
    assert result.exit_code == 2, result.output
    assert str(session.directory() / "contexts.json") in result.stderr
    assert "move it aside" in result.stderr


def test_context_selection_explains_blocked_configuration_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "48")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ("long-configuration-directory-" * 4)))
    session.directory().parent.mkdir()
    session.directory().write_text("a file cannot be used as a configuration directory")
    result = CliRunner().invoke(app, ["context", "use", "local"])
    assert result.exit_code == 2, result.output
    assert str(session.directory() / "contexts.json") in result.stderr
    assert "directory" in result.stderr


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>Welcome to the wrong site</html>"),
        httpx.Response(200, json={"access_token": "secret", "refresh_token": "private", "expires_in": 600}),
    ],
)
def test_login_explains_incompatible_server_reply(tmp_path, monkeypatch, reply):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(remote_login, "authorization", lambda *_: "approved")
    monkeypatch.setattr(session.httpx, "request", lambda *_a, **_k: reply)
    result = CliRunner().invoke(app, ["login", "--host", "https://score.example.test"])
    assert result.exit_code == 2, result.output
    assert "Verify the installation URL" in result.stderr
    assert "private" not in result.stderr
    assert session.config()["active"] == "local"


def test_login_explains_redirect_to_different_server(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(remote_login, "authorization", lambda *_: "approved")
    monkeypatch.setattr(
        session.httpx,
        "request",
        lambda *_a, **_k: httpx.Response(307, headers={"Location": "https://elsewhere.example.test"}),
    )
    result = CliRunner().invoke(app, ["login", "--host", "https://score.example.test"])
    assert result.exit_code == 2, result.output
    assert "canonical" in result.stderr
    assert "pscore login --host" in result.stderr


def test_api_input_errors_identify_field_without_echoing_secret(monkeypatch):
    monkeypatch.setattr(
        session.httpx,
        "request",
        lambda *_a, **_k: httpx.Response(
            422,
            json={"detail": [{"loc": ["body", "verifier"], "msg": "String is too short", "input": "private-verifier"}]},
        ),
    )
    with pytest.raises(typer.BadParameter, match=r"verifier: String is too short") as error:
        session.request("https://score.example.test", "POST", "/api/cli/exchange")
    assert "private-verifier" not in str(error.value)


def test_login_retries_after_an_unusable_credential(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    host = "https://score.example.test"
    key = host + "/broken"
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": key}}})
    credentials = {key: "damaged credential"}
    monkeypatch.setattr(session.keyring, "get_password", lambda _, key: credentials.get(key))
    monkeypatch.setattr(session.keyring, "set_password", lambda _, key, pair: credentials.update({key: pair}))
    monkeypatch.setattr(session.keyring, "delete_password", lambda _, key: credentials.pop(key))
    monkeypatch.setattr(remote_login, "authorization", lambda *_: "approved")

    def send(_method, url, **_options):
        if url.endswith("/exchange"):
            return httpx.Response(
                200, json={"access_token": "pscli.sid.secret", "refresh_token": "private", "expires_in": 60}
            )
        assert url.endswith("/me")
        return httpx.Response(200, json={"user_id": "me", "email": None, "workspaces": []})

    monkeypatch.setattr(session.httpx, "request", send)
    runner = CliRunner()
    reconnect = runner.invoke(app, ["context", "use", host, "--workspace", "workspace"])
    assert reconnect.exit_code == 2, reconnect.output
    assert f"pscore login --host {host}" in " ".join(reconnect.stderr.replace("│", " ").split())
    result = runner.invoke(app, ["login", "--host", host])
    assert result.exit_code == 0, result.output
    assert list(credentials) == [host + "/sid"]
    assert json.loads(credentials[host + "/sid"])["refresh_token"] == "private"


def test_login_reports_unavailable_credential_store_even_if_revoke_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(remote_login, "authorization", lambda *_: "approved")

    def no_keyring(*_args):
        raise session.NoKeyringError

    monkeypatch.setattr(session.keyring, "set_password", no_keyring)

    def send(_method, url, **_options):
        if url.endswith("/exchange"):
            return httpx.Response(
                200, json={"access_token": "pscli.sid.secret", "refresh_token": "private", "expires_in": 60}
            )
        if url.endswith("/me"):
            return httpx.Response(200, json={"user_id": "me", "email": None, "workspaces": []})
        assert url.endswith("/disconnect")
        return httpx.Response(503)

    monkeypatch.setattr(session.httpx, "request", send)
    result = CliRunner().invoke(app, ["login"])
    assert result.exit_code == 2, result.output
    assert "Secret Service" in " ".join(result.stderr.replace("│", " ").split())
    assert session.config()["active"] == "local"


def test_login_revokes_new_session_if_profile_lookup_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(remote_login, "authorization", lambda *_: "approved")
    revoked = []

    def send(_method, url, **options):
        if url.endswith("/exchange"):
            return httpx.Response(
                200, json={"access_token": "pscli.sid.secret", "refresh_token": "private", "expires_in": 60}
            )
        if url.endswith("/me"):
            return httpx.Response(200, text="proxy page")
        assert url.endswith("/disconnect")
        revoked.append(options["json"]["refresh_token"])
        return httpx.Response(204)

    monkeypatch.setattr(session.httpx, "request", send)
    result = CliRunner().invoke(app, ["login"])
    assert result.exit_code == 2, result.output
    assert revoked == ["private"]
    assert session.config()["active"] == "local"


def test_login_explains_a_blocked_local_callback(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    def cannot_bind(*_args):
        raise OSError("blocked")

    monkeypatch.setattr(remote_login, "HTTPServer", cannot_bind)
    result = CliRunner().invoke(app, ["login"])
    assert result.exit_code == 2, result.output
    assert "127.0.0.1" in result.stderr
    assert "loopback" in result.stderr


def test_logout_is_safe_to_repeat_on_a_fresh_installation(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    result = CliRunner().invoke(app, ["logout"])
    assert result.exit_code == 0, result.output
    assert "No hosted terminal session is active" in result.stdout
    assert not session.directory().exists()


def test_context_can_select_workspace_without_repeating_the_active_host(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    host = "https://score.example.test"
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "terminal"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    monkeypatch.setattr(
        session,
        "request",
        lambda *_a, **_k: httpx.Response(200, json={"workspaces": [{"id": "workspace", "url_segment": "workspace"}]}),
    )
    result = CliRunner().invoke(app, ["context", "use", "--workspace", "workspace"])
    assert result.exit_code == 0, result.output
    assert session.config()["hosts"][host]["workspace"] == "workspace"

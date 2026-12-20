"""Connection persistence uses fake credentials and isolated temporary files."""
import json
import subprocess
import sys

import pytest
from streamlit.testing.v1 import AppTest

from tronclass import config, connection_store
from tronclass.config import ROOT
from tronclass.llm import ModelError, OllamaClient


URL = "https://remembered-fixture.invalid/v1"
KEY = "fake-remembered-key"


@pytest.fixture
def fake_protection(monkeypatch):
    # A reversible fake keeps storage and UI tests independent of the host OS.
    def crypt(data, *, decrypt=False):
        prefix = b"fake-protected:"
        if decrypt:
            if not data.startswith(prefix):
                raise OSError("invalid fake ciphertext")
            return data[len(prefix):][::-1]
        return prefix + data[::-1]

    monkeypatch.setattr(connection_store, "_crypt", crypt)


@pytest.fixture(autouse=True)
def saved_model_service(monkeypatch):
    state = {"calls": [], "error": None, "models": [config.REMOTE_OLLAMA_MODEL]}

    def request(self, path, payload=None, timeout=None, headers=None, base_url=None):
        assert path == "/models" and payload is None
        state["calls"].append((self.settings.base_url, headers))
        if state["error"]:
            raise ModelError(state["error"])
        return {"data": [{"id": model} for model in state["models"]]}

    monkeypatch.setattr(OllamaClient, "_request", request)
    return state


def widget(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


def new_app():
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()


@pytest.mark.parametrize("url,key", [(URL, KEY), (URL, ""), ("", KEY)])
def test_saved_connection_roundtrips_without_plaintext(fake_protection, url, key):
    connection_store.save_connection(url, key)
    saved = connection_store.CONNECTION_PATH.read_bytes()
    assert URL.encode() not in saved and KEY.encode() not in saved
    assert connection_store.load_connection() == (url, key)
    connection_store.forget_connection()
    connection_store.forget_connection()
    assert connection_store.load_connection() is None


def test_empty_fields_remove_the_saved_connection(fake_protection):
    connection_store.save_connection(URL, KEY)
    connection_store.save_connection("", "")
    assert not connection_store.CONNECTION_PATH.exists()


def test_cloudflare_storage_is_encrypted_and_independent_from_ollama(fake_protection):
    account = "0123456789abcdef" * 2
    connection_store.save_connection(URL, KEY)
    previous = connection_store.CONNECTION_PATH.read_bytes()
    connection_store.save_cloudflare_connection(account, "fake-cloudflare-token")
    raw = connection_store.CLOUDFLARE_CONNECTION_PATH.read_bytes()
    assert account.encode() not in raw and b"fake-cloudflare-token" not in raw
    assert connection_store.load_cloudflare_connection() == (account, "fake-cloudflare-token")
    connection_store.forget_cloudflare_connection()
    assert connection_store.load_cloudflare_connection() is None
    assert connection_store.CONNECTION_PATH.read_bytes() == previous


def test_cloudflare_ui_remembers_reopens_switches_and_clears(fake_protection):
    account, token = "a" * 32, "fake-cloudflare-token"
    first = new_app()
    first.selectbox(key="model_provider").select("cloudflare_workers").run()
    first.text_input(key="cloudflare_account_id").set_value(account).run()
    first.text_input(key="cloudflare_api_token").set_value(token).run()
    assert connection_store.load_cloudflare_connection() == (account, token)
    first.selectbox(key="model_provider").select("ollama").run()
    first.selectbox(key="model_provider").select("cloudflare").run()
    assert first.text_input(key="cloudflare_api_token").value == token
    second = new_app()
    second.selectbox(key="model_provider").select("cloudflare_workers").run()
    assert not second.exception and not second.error
    assert second.text_input(key="cloudflare_account_id").value == account
    field = second.text_input(key="cloudflare_api_token")
    assert field.value == token and field.proto.type == field.proto.PASSWORD
    widget(second, "button", "清除 Cloudflare 帳戶／Token").click().run()
    assert second.text_input(key="cloudflare_account_id").value == ""
    assert second.text_input(key="cloudflare_api_token").value == ""
    assert connection_store.load_cloudflare_connection() is None
    assert first.text_input(key="cloudflare_api_token").value == token
    third = new_app()
    third.selectbox(key="model_provider").select("cloudflare").run()
    assert third.text_input(key="cloudflare_api_token").value == ""


def test_cloudflare_existing_session_is_migrated_without_retyping(fake_protection):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    app.session_state["model_provider"] = "cloudflare_workers"
    app.session_state["cloudflare_account_id"] = "b" * 32
    app.session_state["cloudflare_api_token"] = "fake-existing-token"
    app.run()
    assert not app.exception
    assert connection_store.load_cloudflare_connection() == ("b" * 32, "fake-existing-token")


def test_cloudflare_failed_save_keeps_session_and_shows_safe_warning(fake_protection, monkeypatch):
    def fail_save(*args):
        raise connection_store.ConnectionStorageError("無法記住連線設定。")
    monkeypatch.setattr(connection_store, "save_cloudflare_connection", fail_save, raising=False)
    app = new_app()
    app.selectbox(key="model_provider").select("cloudflare_workers").run()
    app.text_input(key="cloudflare_api_token").set_value("fake-unsaved-token").run()
    assert not app.exception and app.warning
    assert app.text_input(key="cloudflare_api_token").value == "fake-unsaved-token"
    assert "fake-unsaved-token" not in str([item.value for item in app.warning])


def test_corrupt_cloudflare_record_can_be_cleared_without_blocking_data(fake_protection):
    connection_store.CLOUDFLARE_CONNECTION_PATH.write_bytes(b"corrupt ciphertext")
    app = new_app()
    app.selectbox(key="model_provider").select("cloudflare_workers").run()
    assert not app.exception and app.warning
    assert len(app.tabs[1].get("dataframe")) == 1
    widget(app, "button", "清除 Cloudflare 帳戶／Token").click().run()
    assert not app.exception
    assert not any("無法讀取已記住" in item.value for item in app.warning)
    assert connection_store.load_cloudflare_connection() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows account encryption requires Windows")
def test_cloudflare_windows_encryption_restores_in_new_process():
    account, token = "a" * 32, "fake-cloudflare-token"
    connection_store.save_cloudflare_connection(account, token)
    raw = connection_store.CLOUDFLARE_CONNECTION_PATH.read_bytes()
    assert account.encode() not in raw and token.encode() not in raw
    script = """
import sys
from pathlib import Path
from tronclass import connection_store
connection_store.CLOUDFLARE_CONNECTION_PATH = Path(sys.argv[1])
assert connection_store.load_cloudflare_connection() == (sys.argv[2], sys.argv[3])
"""
    result = subprocess.run([sys.executable, "-c", script, str(connection_store.CLOUDFLARE_CONNECTION_PATH), account, token],
                            cwd=ROOT, capture_output=True, text=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr


def test_failed_replacement_preserves_previous_connection(fake_protection, monkeypatch):
    connection_store.save_connection(URL, KEY)
    previous = connection_store.CONNECTION_PATH.read_bytes()

    def fail_replace(*args):
        raise PermissionError(URL + " " + KEY)

    monkeypatch.setattr(connection_store.os, "replace", fail_replace)
    with pytest.raises(connection_store.ConnectionStorageError) as error:
        connection_store.save_connection(URL, "fake-new-key")
    assert URL not in str(error.value) and KEY not in str(error.value)
    assert connection_store.CONNECTION_PATH.read_bytes() == previous
    assert connection_store.load_connection() == (URL, KEY)
    assert not list(connection_store.CONNECTION_PATH.parent.glob("remote-connection-*.tmp"))


@pytest.mark.parametrize("payload", [b"not json", b"[]", b"{}",
    json.dumps({"version": 2, "base_url": URL, "api_key": KEY}).encode(),
    json.dumps({"version": 1, "base_url": URL, "api_key": 123}).encode()])
def test_invalid_saved_data_has_safe_error(fake_protection, payload):
    connection_store.CONNECTION_PATH.write_bytes(connection_store._crypt(payload))
    with pytest.raises(connection_store.ConnectionStorageError) as error:
        connection_store.load_connection()
    assert URL not in str(error.value) and KEY not in str(error.value)


def test_encryption_failure_never_creates_plaintext_file(monkeypatch):
    def fail_crypt(*args, **kwargs):
        raise OSError(URL + " " + KEY)

    monkeypatch.setattr(connection_store, "_crypt", fail_crypt)
    with pytest.raises(connection_store.ConnectionStorageError) as error:
        connection_store.save_connection(URL, KEY)
    assert not connection_store.CONNECTION_PATH.exists()
    assert URL not in str(error.value) and KEY not in str(error.value)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows account encryption requires Windows")
def test_windows_encryption_restores_in_a_new_process():
    connection_store.save_connection(URL, KEY)
    raw = connection_store.CONNECTION_PATH.read_bytes()
    assert URL.encode() not in raw and KEY.encode() not in raw
    script = """
import sys
from pathlib import Path
from tronclass import connection_store
connection_store.CONNECTION_PATH = Path(sys.argv[1])
assert connection_store.load_connection() == (sys.argv[2], sys.argv[3])
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(connection_store.CONNECTION_PATH), URL, KEY],
        cwd=ROOT, capture_output=True, text=True, timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_ui_checks_remembered_connection_once_per_new_session(fake_protection, saved_model_service):
    first = new_app()
    widget(first, "text_input", "API base URL").set_value(URL).run()
    widget(first, "text_input", "API key").set_value(KEY).run()
    assert not first.exception
    assert connection_store.load_connection() == (URL, KEY)

    assert saved_model_service["calls"] == []  # Typing is not a startup check.
    restored = new_app()
    assert not restored.exception
    assert widget(restored, "text_input", "API base URL").value == URL
    password = widget(restored, "text_input", "API key")
    assert password.value == KEY and password.proto.type == password.proto.PASSWORD
    assert not restored.chat_input[0].disabled
    assert restored.session_state["ollama_connected"]
    assert saved_model_service["calls"] == [(URL, {"Authorization": "Bearer " + KEY})]
    restored.run()
    widget(restored, "selectbox", "資料類別").select("作業").run()
    assert len(saved_model_service["calls"]) == 1
    reopened = new_app()
    assert not reopened.chat_input[0].disabled
    assert len(saved_model_service["calls"]) == 2

    widget(restored, "button", "清除連線／金鑰").click().run()
    assert connection_store.load_connection() is None
    empty = new_app()
    assert widget(empty, "text_input", "API base URL").value == ""
    assert widget(empty, "text_input", "API key").value == ""
    assert widget(first, "text_input", "API key").value == KEY


def test_existing_session_inputs_are_remembered_after_update(fake_protection):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    app.session_state["base_url_ollama_remote"] = URL
    app.session_state["remote_api_key"] = KEY
    app.run()
    assert not app.exception
    assert connection_store.load_connection() == (URL, KEY)


def test_empty_session_open_before_update_keeps_saved_connection(fake_protection):
    connection_store.save_connection(URL, KEY)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    app.session_state["base_url_ollama_remote"] = ""
    app.session_state["remote_api_key"] = ""
    app.run()
    assert not app.exception
    assert connection_store.load_connection() == (URL, KEY)
    assert widget(app, "text_input", "API base URL").value == URL
    assert widget(app, "text_input", "API key").value == KEY


def test_switching_modes_restores_remembered_remote_inputs(fake_protection):
    connection_store.save_connection(URL, KEY)
    app = new_app()
    widget(app, "selectbox", "Ollama 連線方式").select("本機 Ollama").run()
    widget(app, "selectbox", "Ollama 連線方式").select("遠端 Ollama API").run()
    assert not app.exception
    assert widget(app, "text_input", "API base URL").value == URL
    assert widget(app, "text_input", "API key").value == KEY


def test_unreadable_saved_connection_keeps_data_page_available(fake_protection):
    connection_store.CONNECTION_PATH.write_bytes(b"corrupt ciphertext")
    app = new_app()
    assert not app.exception
    assert len(app.tabs[1].get("dataframe")) == 1 and app.warning
    assert widget(app, "text_input", "API key").value == ""


def test_failed_save_reports_safe_warning_and_keeps_input(fake_protection, monkeypatch):
    def fail_save(*args):
        raise connection_store.ConnectionStorageError("無法記住連線設定。")

    monkeypatch.setattr(connection_store, "save_connection", fail_save)
    app = new_app()
    widget(app, "text_input", "API base URL").set_value(URL).run()
    widget(app, "text_input", "API key").set_value(KEY).run()
    assert not app.exception and app.warning
    assert widget(app, "text_input", "API key").value == KEY
    assert KEY not in str([item.value for item in app.warning])


@pytest.mark.parametrize("url,key", [(URL, ""), ("", KEY), (URL, "   "),
    ("http://unsafe-fixture.invalid/v1", KEY)])
def test_startup_skips_incomplete_or_unsafe_saved_connection(fake_protection, saved_model_service, url, key):
    connection_store.save_connection(url, key)
    app = new_app()
    assert not app.exception and not app.chat_input[0].disabled
    assert saved_model_service["calls"] == []


@pytest.mark.parametrize("failure", ["unauthorized", "missing-model"])
def test_failed_startup_check_waits_for_manual_retry(fake_protection, saved_model_service, failure):
    connection_store.save_connection(URL, KEY)
    if failure == "unauthorized":
        saved_model_service["error"] = "HTTP 401，請確認 API key。"
    else:
        saved_model_service["models"] = ["unrelated-fixture-model"]
    app = new_app()
    assert not app.exception and app.error
    assert not app.session_state["ollama_connected"]
    assert not app.chat_input[0].disabled
    assert len(saved_model_service["calls"]) == 1
    assert KEY not in str([item.value for item in app.error])
    assert URL not in str([item.value for item in app.error])
    app.run()
    assert len(saved_model_service["calls"]) == 1
    saved_model_service["error"] = None
    saved_model_service["models"] = [config.REMOTE_OLLAMA_MODEL]
    widget(app, "button", "檢查連線").click().run()
    assert not app.exception and not app.error
    assert not app.chat_input[0].disabled
    assert len(saved_model_service["calls"]) == 2

"""Language choices survive new browser sessions without involving a model."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT
from tronclass import i18n


def open_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert not app.exception
    return app


def test_language_choice_survives_reopening_in_both_directions(monkeypatch):
    monkeypatch.setenv("TRONCLASS_UI_LANGUAGE", "en")
    first = open_app()
    assert first.selectbox(key="ui_language").value == "en"
    first.selectbox(key="ui_language").select("zh").run()
    assert not first.exception

    reopened = open_app()
    assert reopened.selectbox(key="ui_language").value == "zh"
    assert reopened.title[0].value == "📚 TronClass 課業助理"
    reopened.selectbox(key="ui_language").select("en").run()
    assert not reopened.exception
    assert open_app().selectbox(key="ui_language").value == "en"


@pytest.mark.parametrize("content", ["broken", "[]", "null", '{"language": "xx"}', '{"language": []}'])
def test_invalid_saved_language_falls_back_to_default(content, monkeypatch):
    i18n.LANGUAGE_PATH.write_text(content, encoding="utf-8")
    monkeypatch.setenv("TRONCLASS_UI_LANGUAGE", "zh")
    assert i18n.default_language() == "zh"


def test_first_launch_does_not_overwrite_or_save_a_default(monkeypatch):
    monkeypatch.delenv("TRONCLASS_UI_LANGUAGE", raising=False)
    assert open_app().selectbox(key="ui_language").value == "en"
    assert not i18n.LANGUAGE_PATH.exists()


def test_failed_save_keeps_selection_and_shows_notice(monkeypatch):
    monkeypatch.setenv("TRONCLASS_UI_LANGUAGE", "en")
    app = open_app()
    i18n.LANGUAGE_PATH.mkdir()
    app.selectbox(key="ui_language").select("zh").run()
    assert not app.exception
    assert app.selectbox(key="ui_language").value == "zh"
    assert any("無法保存語言設定" in item.value for item in app.warning)


def test_save_creates_missing_directory_and_rejects_invalid_values(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "LANGUAGE_PATH", tmp_path / "nested" / "ui-language.json")
    i18n.save_language("zh")
    assert json.loads(i18n.LANGUAGE_PATH.read_text(encoding="utf-8")) == {"language": "zh"}
    with pytest.raises(ValueError):
        i18n.save_language("unsupported")
    assert i18n.default_language() == "zh"

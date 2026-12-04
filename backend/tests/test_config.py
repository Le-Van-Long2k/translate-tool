import json
import sys

import pytest

import backend.config as config
from backend.translator.translator_factory import TranslatorType
from backend.utils.languages import SourceLang, TargetLang


def test_get_default_config_loads_json_settings(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "translate_model": "google_translator",
                "source_lang": "ja",
                "font_size_ratio": 1.25,
                "log_level": "debug",
                "paddle_ocr_vertical_text": False,
                "local_llm_url": "http://localhost:8085/v1/chat/completions",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "get_config_path", lambda: settings_path)
    for env_name in config._SETTING_ENV_NAMES.values():
        monkeypatch.delenv(env_name, raising=False)

    loaded = config.get_default_config()

    assert loaded["translate_model"] is TranslatorType.GoogleTranslator
    assert loaded["source_lang"] is SourceLang.ja
    assert loaded["target_lang"] is TargetLang.vi
    assert loaded["font_size_ratio"] == 1.25
    assert loaded["log_level"] == "DEBUG"
    assert config.os.environ["PADDLE_OCR_VERTICAL_TEXT"] == "false"
    assert config.os.environ["LOCAL_LLM_URL"] == "http://localhost:8085/v1/chat/completions"


def test_get_config_path_uses_executable_directory_when_frozen(tmp_path, monkeypatch):
    executable_dir = tmp_path / "dist"
    executable_dir.mkdir()
    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(config.sys, "executable", str(executable_dir / "OCRTranslator.exe"))

    assert config.get_config_path() == executable_dir / "config" / "settings.json"


def test_get_default_config_rejects_unknown_enum_values(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps({"translate_model": "unsupported"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "get_config_path", lambda: settings_path)
    for env_name in config._SETTING_ENV_NAMES.values():
        monkeypatch.delenv(env_name, raising=False)

    with pytest.raises(ValueError, match="Invalid value for TRANSLATE_MODEL"):
        config.get_default_config()


def test_get_default_config_rejects_unknown_log_levels(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"log_level": "TRACE"}), encoding="utf-8")
    monkeypatch.setattr(config, "get_config_path", lambda: settings_path)
    for env_name in config._SETTING_ENV_NAMES.values():
        monkeypatch.delenv(env_name, raising=False)

    with pytest.raises(ValueError, match="Invalid value for LOG_LEVEL"):
        config.get_default_config()


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("{invalid json", "Invalid JSON"),
        ('["not", "an object"]', "must be a JSON object"),
        ('{"unknown_setting": true}', "Unknown settings"),
    ],
)
def test_load_config_file_reports_invalid_settings(tmp_path, monkeypatch, contents, message):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(config, "get_config_path", lambda: settings_path)

    with pytest.raises(ValueError, match=message):
        config._load_config_file()

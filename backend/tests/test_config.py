import sys

import pytest

import backend.config as config
from backend.inpainting.inpainter_factory import InpainterType
from backend.ocr_engine.ocr_factory import OCREngineType
from backend.translator.translator_factory import TranslatorType
from backend.utils.languages import SourceLang, TargetLang


def _clear_config_environment(monkeypatch):
    for env_name in config._SETTING_ENV_NAMES.values():
        monkeypatch.delenv(env_name, raising=False)


def _write_config(tmp_path, monkeypatch, contents):
    config_path = tmp_path / "config.toml"
    config_path.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(config, "get_config_path", lambda: config_path)
    _clear_config_environment(monkeypatch)
    return config_path


def test_get_default_config_loads_active_model_profiles(tmp_path, monkeypatch):
    _write_config(
        tmp_path,
        monkeypatch,
        """
[app]
log_level = "debug"

[language]
source_lang = "ja"
target_lang = "vi"

[detector]
active_engine = "comic"
[detector.comic]
engine = "rt_detr_comic_detector"
enabled = true

[ocr]
active_engine = "turboocr"
[ocr.turboocr]
enabled = true
engine = "turboocr"
api_url = "http://127.0.0.1:9080"
api_endpoint = "/ocr"
timeout = 60

[inpainting]
active_engine = "cv"
[inpainting.cv]
engine = "opencv"

[translator]
active_engine = "google"
[translator.google]
engine = "google_translator"
[translator.local_llm]
engine = "llm_translator"
url = "http://localhost:8085/v1/chat/completions"
model = "local-model"
timeout = 45
system_prompt = "Translate naturally"
""",
    )

    loaded = config.get_default_config()

    assert loaded["detect_model"].value == "rt_detr_comic_detector"
    assert loaded["ocr_model"] is OCREngineType.TURBO_OCR
    assert loaded["inpaint_model"] is InpainterType.OPENCV
    assert loaded["translate_model"] is TranslatorType.GoogleTranslator
    assert loaded["source_lang"] is SourceLang.ja
    assert loaded["target_lang"] is TargetLang.vi
    assert loaded["log_level"] == "DEBUG"
    assert config.os.environ["TURBO_OCR_API_URL"] == "http://127.0.0.1:9080/ocr"
    assert config.os.environ["TURBO_OCR_TIMEOUT"] == "60"


def test_config_switches_active_ocr_and_translator_profiles(tmp_path, monkeypatch):
    _write_config(
        tmp_path,
        monkeypatch,
        """
[ocr]
active_engine = "turboocr"
[ocr.turboocr]
enabled = true
engine = "turboocr"
api_url = "http://127.0.0.1:9080/"
api_endpoint = "/ocr/raw"
timeout = 60

[translator]
active_engine = "local_llm"
[translator.google]
engine = "google_translator"
[translator.local_llm]
engine = "llm_translator"
url = "http://localhost:8085/v1/chat/completions"
model = "qwen-local"
timeout = 35
system_prompt = "Translate to Vietnamese"
""",
    )

    loaded = config.get_default_config()

    assert loaded["ocr_model"] is OCREngineType.TURBO_OCR
    assert loaded["translate_model"] is TranslatorType.LLMTranslator
    assert config.os.environ["TURBO_OCR_API_URL"] == "http://127.0.0.1:9080/ocr/raw"
    assert config.os.environ["TURBO_OCR_TIMEOUT"] == "60"
    assert config.os.environ["LOCAL_LLM_URL"] == "http://localhost:8085/v1/chat/completions"
    assert config.os.environ["LOCAL_LLM_MODEL"] == "qwen-local"
    assert config.os.environ["LOCAL_LLM_TIMEOUT"] == "35"
    assert config.os.environ["TRANSLATE_SYSTEM_PROMPT"] == "Translate to Vietnamese"


def test_get_config_path_uses_executable_directory_when_frozen(tmp_path, monkeypatch):
    executable_dir = tmp_path / "dist"
    executable_dir.mkdir()
    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(config.sys, "executable", str(executable_dir / "OCRTranslator.exe"))

    assert config.get_config_path() == executable_dir / "config" / "config.toml"


def test_get_default_config_rejects_unregistered_model(tmp_path, monkeypatch):
    _write_config(
        tmp_path,
        monkeypatch,
        """
[detector]
active_engine = "yolo"
[detector.yolo]
engine = "yolov8"
""",
    )

    with pytest.raises(ValueError, match="not registered in the detector factory"):
        config.get_default_config()


def test_get_default_config_rejects_unknown_log_levels(tmp_path, monkeypatch):
    _write_config(tmp_path, monkeypatch, '[app]\nlog_level = "TRACE"\n')

    with pytest.raises(ValueError, match="Invalid value for LOG_LEVEL"):
        config.get_default_config()


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("[ocr\nactive_engine = ", "Invalid TOML"),
        ("unknown = true", "Unknown config sections"),
        ("[app]\nunknown_setting = true", "Unknown settings in"),
        ('[app]\nlog_level = ["TRACE"]', "must be a scalar value"),
        (
            '[ocr]\nactive_engine = "paddleocr"\n[ocr.paddleocr]\n'
            'engine = "paddleocr"',
            "Invalid value for OCR_MODEL",
        ),
    ],
)
def test_load_config_file_reports_invalid_settings(
    tmp_path, monkeypatch, contents, message
):
    config_path = tmp_path / "config.toml"
    config_path.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(config, "get_config_path", lambda: config_path)

    with pytest.raises(ValueError, match=message):
        config._load_config_file()

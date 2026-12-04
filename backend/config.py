import json
import os
import sys
from pathlib import Path

from backend.bubble_detector.bubble_detector_factory import BubbleDetectorType
from backend.inpainting.inpainter_factory import InpainterType
from backend.ocr_engine.ocr_factory import OCREngineType
from backend.translator.translator_factory import TranslatorType
from backend.utils.languages import SourceLang, TargetLang

_SETTING_ENV_NAMES = {
    "detect_model": "DETECT_MODEL",
    "ocr_model": "OCR_MODEL",
    "paddle_ocr_model_size": "PADDLE_OCR_MODEL_SIZE",
    "paddle_ocr_vertical_text": "PADDLE_OCR_VERTICAL_TEXT",
    "paddle_ocr_detection_model_name": "PADDLE_OCR_DETECTION_MODEL_NAME",
    "paddle_ocr_recognition_model_name": "PADDLE_OCR_RECOGNITION_MODEL_NAME",
    "turbo_ocr_api_url": "TURBO_OCR_API_URL",
    "inpaint_model": "INPAINTER_MODEL",
    "translate_model": "TRANSLATE_MODEL",
    "local_llm_url": "LOCAL_LLM_URL",
    "source_lang": "SOURCE_LANG",
    "target_lang": "TARGET_LANG",
    "translate_target_lang": "TRANSLATE_TARGET_LANG",
    "font_size_ratio": "FONT_SIZE_RATIO",
    "translate_system_prompt": "TRANSLATE_SYSTEM_PROMPT",
    "log_level": "LOG_LEVEL",
}

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def get_config_path() -> Path:
    if getattr(sys, "frozen", False):
        project_dir = Path(sys.executable).resolve().parent
        return project_dir / "config" / "settings.json"

    project_dir = Path(__file__).resolve().parents[1]
    settings_path = project_dir / "config" / "settings.json"
    if settings_path.exists():
        return settings_path
    return project_dir / "config" / "settings.example.json"


def _load_config_file() -> None:
    config_path = get_config_path()
    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            settings = json.load(config_file)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Configuration file not found: {config_path}. "
            "Place config\\settings.json next to the executable."
        ) from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON configuration in {config_path}") from exc

    if not isinstance(settings, dict):
        raise ValueError(f"Configuration in {config_path} must be a JSON object")

    unknown_settings = settings.keys() - _SETTING_ENV_NAMES.keys()
    if unknown_settings:
        names = ", ".join(sorted(unknown_settings))
        raise ValueError(f"Unknown settings in {config_path}: {names}")

    for setting_name, env_name in _SETTING_ENV_NAMES.items():
        value = settings.get(setting_name)
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            raise ValueError(f"Setting '{setting_name}' must be a scalar value")
        os.environ[env_name] = str(value).lower() if isinstance(value, bool) else str(value)


def _coerce_enum(enum_cls, env_name: str, default):
    value = os.getenv(env_name)
    if value is None:
        return default

    normalized = value.strip()
    for member in enum_cls:
        if normalized.lower() in {member.name.lower(), member.value.lower()}:
            return member

    try:
        return enum_cls(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid value for {env_name}: {value!r}") from exc


def _coerce_log_level() -> str:
    value = os.getenv("LOG_LEVEL", "ERROR")
    normalized = value.strip().upper()
    if normalized not in _LOG_LEVELS:
        choices = ", ".join(sorted(_LOG_LEVELS))
        raise ValueError(f"Invalid value for LOG_LEVEL: {value!r}; choose one of: {choices}")
    return normalized


def get_default_config() -> dict:
    _load_config_file()

    return {
        "font_size_ratio": float(os.getenv("FONT_SIZE_RATIO", "1.0")),
        "log_level": _coerce_log_level(),
        "detect_model": _coerce_enum(
            BubbleDetectorType,
            "DETECT_MODEL",
            BubbleDetectorType.RTDETR_COMIC_DETECTOR,
        ),
        "ocr_model": _coerce_enum(
            OCREngineType,
            "OCR_MODEL",
            OCREngineType.PADDLE_OCR,
        ),
        "inpaint_model": _coerce_enum(
            InpainterType,
            "INPAINTER_MODEL",
            InpainterType.OPENCV,
        ),
        "translate_model": _coerce_enum(
            TranslatorType,
            "TRANSLATE_MODEL",
            TranslatorType.GoogleTranslator,
        ),
        "source_lang": _coerce_enum(
            SourceLang,
            "SOURCE_LANG",
            SourceLang.auto,
        ),
        "target_lang": _coerce_enum(
            TargetLang,
            "TARGET_LANG",
            TargetLang.vi,
        ),
    }

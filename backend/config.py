import os
import sys
import tomllib
from pathlib import Path

from backend.bubble_detector.bubble_detector_factory import (
    MODEL_REGISTRY as DETECTOR_MODEL_REGISTRY,
    BubbleDetectorType,
)
from backend.inpainting.inpainter_factory import (
    MODEL_REGISTRY as INPAINTER_MODEL_REGISTRY,
    InpainterType,
)
from backend.ocr_engine.ocr_factory import (
    MODEL_REGISTRY as OCR_MODEL_REGISTRY,
    OCREngineType,
)
from backend.translator.translator_factory import (
    MODEL_REGISTRY as TRANSLATOR_MODEL_REGISTRY,
    TranslatorType,
)
from backend.utils.languages import SourceLang, TargetLang

_SETTING_ENV_NAMES = {
    "detect_model": "DETECT_MODEL",
    "ocr_model": "OCR_MODEL",
    "turbo_ocr_api_url": "TURBO_OCR_API_URL",
    "turbo_ocr_timeout": "TURBO_OCR_TIMEOUT",
    "inpaint_model": "INPAINTER_MODEL",
    "translate_model": "TRANSLATE_MODEL",
    "local_llm_url": "LOCAL_LLM_URL",
    "local_llm_model": "LOCAL_LLM_MODEL",
    "local_llm_timeout": "LOCAL_LLM_TIMEOUT",
    "source_lang": "SOURCE_LANG",
    "target_lang": "TARGET_LANG",
    "translate_target_lang": "TRANSLATE_TARGET_LANG",
    "translate_system_prompt": "TRANSLATE_SYSTEM_PROMPT",
    "log_level": "LOG_LEVEL",
}

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

_COMMON_TABLE_ENV_NAMES = {
    "app": {
        "log_level": _SETTING_ENV_NAMES["log_level"],
    },
    "language": {
        "source_lang": _SETTING_ENV_NAMES["source_lang"],
        "target_lang": _SETTING_ENV_NAMES["target_lang"],
        "translate_target_lang": _SETTING_ENV_NAMES["translate_target_lang"],
    },
}

_MODEL_GROUPS = {
    "detector": {
        "environment": _SETTING_ENV_NAMES["detect_model"],
        "enum": BubbleDetectorType,
        "registry": DETECTOR_MODEL_REGISTRY,
        "aliases": {},
    },
    "ocr": {
        "environment": _SETTING_ENV_NAMES["ocr_model"],
        "enum": OCREngineType,
        "registry": OCR_MODEL_REGISTRY,
        "aliases": {"turboocr": "turbo_ocr"},
    },
    "inpainting": {
        "environment": _SETTING_ENV_NAMES["inpaint_model"],
        "enum": InpainterType,
        "registry": INPAINTER_MODEL_REGISTRY,
        "aliases": {},
    },
    "translator": {
        "environment": _SETTING_ENV_NAMES["translate_model"],
        "enum": TranslatorType,
        "registry": TRANSLATOR_MODEL_REGISTRY,
        "aliases": {"local_llm": "llm_translator"},
    },
}

_PROFILE_FIELDS = {
    "detector": {
        "rt_detr_comic_detector": {"engine", "enabled"},
    },
    "ocr": {
        "turbo_ocr": {"engine", "enabled", "api_url", "api_endpoint", "timeout"},
    },
    "inpainting": {
        "lama": {"engine", "enabled"},
        "opencv": {"engine", "enabled"},
    },
    "translator": {
        "google_translator": {"engine", "enabled"},
        "llm_translator": {"engine", "enabled", "model", "url", "timeout", "system_prompt"},
    },
}

_PROFILE_STRING_FIELDS = {
    "model",
    "api_url",
    "api_endpoint",
    "url",
    "system_prompt",
}


def get_config_path() -> Path:
    if getattr(sys, "frozen", False):
        project_dir = Path(sys.executable).resolve().parent
        return project_dir / "config" / "config.toml"

    project_dir = Path(__file__).resolve().parents[1]
    config_path = project_dir / "config" / "config.toml"
    if config_path.exists():
        return config_path
    return project_dir / "config" / "config.example.toml"


def _load_config_file() -> None:
    config_path = get_config_path()
    try:
        with config_path.open("rb") as config_file:
            settings = tomllib.load(config_file)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Configuration file not found: {config_path}. "
            "Place config\\config.toml next to the executable."
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Invalid TOML configuration in {config_path}") from exc

    if not isinstance(settings, dict):
        raise ValueError(f"Configuration in {config_path} must be a TOML table")

    allowed_sections = set(_COMMON_TABLE_ENV_NAMES) | set(_MODEL_GROUPS)
    unknown_sections = settings.keys() - allowed_sections
    if unknown_sections:
        names = ", ".join(sorted(unknown_sections))
        raise ValueError(f"Unknown config sections in {config_path}: {names}")

    for section_name, env_names in _COMMON_TABLE_ENV_NAMES.items():
        section = settings.get(section_name, {})
        if not isinstance(section, dict):
            raise ValueError(f"Section [{section_name}] must be a TOML table")
        unknown_settings = section.keys() - env_names.keys()
        if unknown_settings:
            names = ", ".join(sorted(unknown_settings))
            raise ValueError(f"Unknown settings in [{section_name}]: {names}")
        for setting_name, value in section.items():
            _set_environment_value(env_names[setting_name], value)

    for group_name in _MODEL_GROUPS:
        section = settings.get(group_name)
        if section is not None:
            _load_component_config(group_name, section)


def _set_environment_value(name: str, value) -> None:
    if isinstance(value, (dict, list)):
        raise ValueError(f"Setting '{name}' must be a scalar value")
    os.environ[name] = str(value).lower() if isinstance(value, bool) else str(value)


def _normalize_engine(group_name: str, value) -> str:
    group = _MODEL_GROUPS[group_name]
    if not isinstance(value, str):
        raise ValueError(f"Engine in [{group_name}] must be a string")

    normalized = value.strip().lower()
    normalized = group["aliases"].get(normalized, normalized)
    model_type = next(
        (
            member
            for member in group["enum"]
            if normalized in {member.name.lower(), member.value.lower()}
        ),
        None,
    )
    if model_type is None:
        raise ValueError(f"Invalid value for {group['environment']}: {value!r}")
    if model_type not in group["registry"]:
        raise ValueError(
            f"Model {value!r} is declared but not registered in the {group_name} factory"
        )
    return model_type.value


def _validate_profile(group_name: str, profile_name: str, profile) -> dict:
    if not isinstance(profile, dict):
        raise ValueError(f"Profile [{group_name}.{profile_name}] must be a TOML table")
    if "engine" not in profile:
        raise ValueError(f"Profile [{group_name}.{profile_name}] requires an engine")

    engine = _normalize_engine(group_name, profile["engine"])
    allowed_fields = _PROFILE_FIELDS[group_name][engine]
    unknown_fields = profile.keys() - allowed_fields
    if unknown_fields:
        names = ", ".join(sorted(unknown_fields))
        raise ValueError(f"Unknown settings in [{group_name}.{profile_name}]: {names}")

    for key, value in profile.items():
        if key == "engine":
            continue
        if key == "enabled":
            if not isinstance(value, bool):
                raise ValueError(
                    f"Setting '{group_name}.{profile_name}.enabled' must be a boolean"
                )
        elif key == "timeout":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(
                    f"Setting '{group_name}.{profile_name}.{key}' must be a number"
                )
            if value <= 0:
                raise ValueError(
                    f"Setting '{group_name}.{profile_name}.{key}' must be greater than zero"
                )
        elif key in _PROFILE_STRING_FIELDS and not isinstance(value, str):
            raise ValueError(
                f"Setting '{group_name}.{profile_name}.{key}' must be a string"
            )
        elif isinstance(value, (dict, list)):
            raise ValueError(
                f"Setting '{group_name}.{profile_name}.{key}' must be a scalar value"
            )
    return {**profile, "engine": engine}


def _load_component_config(group_name: str, section) -> None:
    if not isinstance(section, dict):
        raise ValueError(f"Section [{group_name}] must be a TOML table")
    active_profile = section.get("active_engine")
    if not isinstance(active_profile, str) or not active_profile.strip():
        raise ValueError(f"Section [{group_name}] requires an active_engine")

    profiles = {
        name: _validate_profile(group_name, name, profile)
        for name, profile in section.items()
        if name != "active_engine"
    }
    if active_profile not in profiles:
        raise ValueError(
            f"Active profile {active_profile!r} is missing from [{group_name}]"
        )

    selected_profile = profiles[active_profile]
    if selected_profile.get("enabled", True) is not True:
        raise ValueError(f"Active profile [{group_name}.{active_profile}] must be enabled")
    os.environ[_MODEL_GROUPS[group_name]["environment"]] = selected_profile["engine"]

    if group_name == "ocr":
        if "api_url" in selected_profile:
            api_url = selected_profile["api_url"].rstrip("/")
            endpoint = selected_profile.get("api_endpoint")
            if endpoint is not None:
                api_url = f"{api_url}/{endpoint.lstrip('/')}"
            _set_environment_value(_SETTING_ENV_NAMES["turbo_ocr_api_url"], api_url)
        elif "api_endpoint" in selected_profile:
            raise ValueError(
                f"Profile [ocr.{active_profile}] requires api_url when api_endpoint is set"
            )
        if "timeout" in selected_profile:
            _set_environment_value(
                _SETTING_ENV_NAMES["turbo_ocr_timeout"], selected_profile["timeout"]
            )
    elif group_name == "translator" and selected_profile["engine"] == "llm_translator":
        for field, setting_name in (
            ("model", "local_llm_model"),
            ("url", "local_llm_url"),
            ("timeout", "local_llm_timeout"),
            ("system_prompt", "translate_system_prompt"),
        ):
            if field in selected_profile:
                _set_environment_value(
                    _SETTING_ENV_NAMES[setting_name], selected_profile[field]
                )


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
        "log_level": _coerce_log_level(),
        "detect_model": _coerce_enum(
            BubbleDetectorType,
            "DETECT_MODEL",
            BubbleDetectorType.RTDETR_COMIC_DETECTOR,
        ),
        "ocr_model": _coerce_enum(
            OCREngineType,
            "OCR_MODEL",
            OCREngineType.TURBO_OCR,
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

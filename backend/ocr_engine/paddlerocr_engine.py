import json
import logging
import os
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from backend.ocr_engine.ocr_engine import OCREngine

logger = logging.getLogger("OCR_ENGINE")

_MODEL_PRESETS = {
    "tiny": ("PP-OCRv6_tiny_det", "PP-OCRv6_tiny_rec"),
    "small": ("PP-OCRv6_small_det", "PP-OCRv6_small_rec"),
    "medium": ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
    "server": ("PP-OCRv5_server_det", "PP-OCRv5_server_rec"),
}


def _read_bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value")


class PaddleOCREngine(OCREngine):
    def __init__(
        self,
        model_size: str | None = None,
        vertical_text: bool | None = None,
        detection_model_name: str | None = None,
        recognition_model_name: str | None = None,
    ):
        self.model_size = (
            model_size or os.getenv("PADDLE_OCR_MODEL_SIZE", "medium")
        ).strip().lower()
        if self.model_size not in _MODEL_PRESETS:
            choices = ", ".join(_MODEL_PRESETS)
            raise ValueError(f"Unsupported PaddleOCR model size; choose one of: {choices}")

        if vertical_text is None:
            vertical_text = _read_bool_env("PADDLE_OCR_VERTICAL_TEXT", True)
        self.vertical_text = vertical_text

        preset_detection, preset_recognition = _MODEL_PRESETS[self.model_size]
        self.detection_model_name = (
            detection_model_name
            or os.getenv("PADDLE_OCR_DETECTION_MODEL_NAME")
            or preset_detection
        )
        self.recognition_model_name = (
            recognition_model_name
            or os.getenv("PADDLE_OCR_RECOGNITION_MODEL_NAME")
            or (
                "PP-OCRv5_server_rec"
                if self.vertical_text
                else preset_recognition
            )
        )

        try:
            from paddleocr import PaddleOCR
        except ImportError as exc:
            raise RuntimeError(
                "PaddleOCR is selected but its Python package or PaddlePaddle "
                "runtime is unavailable. Install the Windows-compatible "
                "PaddleOCR dependencies first."
            ) from exc

        self._ocr = PaddleOCR(
            text_detection_model_name=self.detection_model_name,
            text_recognition_model_name=self.recognition_model_name,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            enable_mkldnn=False,
        )

        logger.info(
            "PaddleOCR initialized: detector=%s, recognizer=%s, vertical_text=%s",
            self.detection_model_name,
            self.recognition_model_name,
            self.vertical_text,
        )

    @staticmethod
    def _result_data(result: Any) -> Mapping[str, Any]:
        data = result
        json_value = getattr(result, "json", None)
        if json_value is not None:
            data = json_value() if callable(json_value) else json_value
            if isinstance(data, str):
                data = json.loads(data)

        if not isinstance(data, Mapping):
            raise TypeError("PaddleOCR predict() returned an unsupported result")

        nested_data = data.get("res", data)
        if not isinstance(nested_data, Mapping):
            raise TypeError("PaddleOCR result 'res' field must be a mapping")
        return nested_data

    @staticmethod
    def _polygon(box: Any) -> list[list[float]]:
        points = np.asarray(box)
        if points.size == 0:
            return []

        if points.ndim == 1 and points.size == 4:
            x1, y1, x2, y2 = points.tolist()
            points = np.asarray(
                [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            )

        if points.ndim != 2 or points.shape[1] != 2 or points.shape[0] < 3:
            raise ValueError(f"Unsupported PaddleOCR text box shape: {points.shape}")

        return points.astype(float).tolist()

    @staticmethod
    def _font_size(boxes: list[list[list[float]]]) -> int:
        sizes = []
        for box in boxes:
            points = np.asarray(box)
            width = float(np.ptp(points[:, 0]))
            height = float(np.ptp(points[:, 1]))
            size = min(width, height)
            if size > 0:
                sizes.append(size)
        return round(float(np.mean(sizes))) if sizes else 0

    def _ocr_one(self, image: np.ndarray | None) -> dict[str, Any]:
        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return {"text": "", "boxes": [], "font_size": 0}
        if self._ocr is None:
            raise RuntimeError("PaddleOCR engine is closed")

        started = time.perf_counter()
        results = self._ocr.predict(image)
        elapsed = time.perf_counter() - started
        texts: list[str] = []
        boxes: list[list[list[float]]] = []

        for result in results:
            data = self._result_data(result)
            result_texts = data.get("rec_texts", [])
            result_boxes = data.get("dt_polys")
            if result_boxes is None:
                result_boxes = data.get("rec_polys")
            if result_boxes is None:
                result_boxes = data.get("rec_boxes")

            texts.extend(str(text) for text in result_texts if text)
            if result_boxes is not None:
                boxes.extend(self._polygon(box) for box in result_boxes)

        text = " ".join(texts)
        logger.debug("OCR completed in %.3fs: %s", elapsed, text)

        return {
            "text": text,
            "boxes": boxes,
            "font_size": self._font_size(boxes),
        }

    def ocr(self, images: np.ndarray | list[np.ndarray | None]) -> list[dict[str, Any]]:
        if isinstance(images, np.ndarray):
            images = [images]
        return [self._ocr_one(image) for image in images]

    def close(self) -> None:
        self._ocr = None
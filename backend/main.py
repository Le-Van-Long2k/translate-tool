import asyncio
import gc
import inspect
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import cv2
import numpy as np
import torch

from backend.bubble_detector.bubble_detector_factory import (
    BubbleDetectorFactory,
    BubbleDetectorType,
)
from backend.config import get_default_config
from backend.inpainting.inpainter_factory import InpainterFactory, InpainterType
from backend.ocr_engine.ocr_factory import OCREngineFactory, OCREngineType
from backend.text_renderer.pil_centered_text import PILCenteredTextRenderer
from backend.translator.translator_factory import TranslatorFactory, TranslatorType
from backend.utils.languages import SourceLang, TargetLang
from backend.utils.logger import setup_logger

logger = logging.getLogger("BACKEND")


@dataclass
class BackendConfig:
    detect_model: BubbleDetectorType
    ocr_model: OCREngineType
    inpaint_model: InpainterType
    translate_model: TranslatorType
    source_lang: SourceLang
    target_lang: TargetLang


class TranslationBackend:
    def __init__(self):
        config = get_default_config()
        setup_logger(config.pop("log_level"))
        self.config = BackendConfig(**config)
        self.detector = None
        self.ocr = None
        self.translator = None
        self.inpainter = None
        self.renderer = PILCenteredTextRenderer()
        self._process_lock = threading.Lock()
        self._model_lock = threading.Lock()

    def models_loaded(self) -> bool:
        return all(
            model is not None
            for model in (self.detector, self.ocr, self.translator, self.inpainter)
        )

    def load_models(self) -> None:
        with self._model_lock:
            if self.models_loaded():
                return

            started = time.perf_counter()
            logger.info("Loading models...")
            detector = BubbleDetectorFactory.create(self.config.detect_model)
            ocr = OCREngineFactory.create(self.config.ocr_model)
            translator = TranslatorFactory.create(self.config.translate_model)
            inpainter = InpainterFactory.create(self.config.inpaint_model)

            self.detector = detector
            self.ocr = ocr
            self.translator = translator
            self.inpainter = inpainter
            logger.info(
                "Models loaded in %.3fs",
                time.perf_counter() - started,
            )

    def _ensure_models_loaded(self) -> None:
        if not self.models_loaded():
            self.load_models()

    @staticmethod
    async def _close_model(model) -> None:
        close = getattr(model, "close", None)
        if close is None:
            return

        result = close()
        if inspect.isawaitable(result):
            await result

    @staticmethod
    def _run_async(coroutine):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coroutine)

        coroutine.close()
        raise RuntimeError("Backend methods must run outside an asyncio event loop")

    @staticmethod
    def _read_image(data: bytes | np.ndarray) -> np.ndarray:
        if isinstance(data, np.ndarray):
            image = data
        else:
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)

        if image is None or image.size == 0:
            raise ValueError("Invalid image data")
        return image

    async def _translate_batch(self, texts: list[str]) -> list[str]:
        try:
            return await self.translator.translate_batch(
                texts,
                from_lang=self.config.source_lang,
                to_lang=self.config.target_lang,
            )
        finally:
            await self._close_model(self.translator)

    @staticmethod
    def _crop_bubbles(image: np.ndarray, boxes) -> list[np.ndarray | None]:
        bubbles = []
        height, width = image.shape[:2]
        for x1, y1, x2, y2 in boxes:
            x1 = max(0, int(x1))
            y1 = max(0, int(y1))
            x2 = min(width, int(x2))
            y2 = min(height, int(y2))
            bubbles.append(image[y1:y2, x1:x2] if x2 > x1 and y2 > y1 else None)
        return bubbles

    async def _process_one_image(
        self,
        image: np.ndarray,
        conf_threshold: float,
    ) -> np.ndarray:
        detect_started = time.perf_counter()
        with torch.inference_mode():
            boxes = self.detector.detect(image, conf_threshold)
        detect_elapsed = time.perf_counter() - detect_started

        bubbles = self._crop_bubbles(image, boxes)
        ocr_started = time.perf_counter()
        ocr_results = self.ocr.ocr(bubbles)
        ocr_elapsed = time.perf_counter() - ocr_started
        original_texts = [result.get("text", "").strip() for result in ocr_results]

        concurrent_started = time.perf_counter()
        translated_texts, cleaned = await asyncio.gather(
            self._translate_batch(original_texts),
            asyncio.to_thread(
                self.inpainter.inpaint_from_boxes,
                image=image,
                crop_boxes=boxes,
                ocr_results=ocr_results,
            ),
        )
        concurrent_elapsed = time.perf_counter() - concurrent_started

        final_image = cleaned.copy()
        render_started = time.perf_counter()
        for box, text, ocr_result in zip(
            boxes,
            translated_texts,
            ocr_results,
            strict=True,
        ):
            if text:
                final_image = self.renderer.draw_text_in_box(
                    final_image,
                    str(text),
                    box,
                    font_size=ocr_result["font_size"],
                )
        render_elapsed = time.perf_counter() - render_started

        logger.info(
            "Pipeline timings: detect=%.3fs, OCR=%.3fs, "
            "translation+inpainting=%.3fs, render=%.3fs",
            detect_elapsed,
            ocr_elapsed,
            concurrent_elapsed,
            render_elapsed,
        )
        return final_image

    def translate_comic(
        self,
        image_data: bytes | np.ndarray,
        conf_threshold: float = 0.25,
    ) -> np.ndarray:
        image = self._read_image(image_data)
        with self._process_lock:
            self._ensure_models_loaded()
            started = time.perf_counter()
            result = self._run_async(
                self._process_one_image(
                    image,
                    conf_threshold,
                )
            )
            logger.info("Comic translation completed in %.2fs", time.perf_counter() - started)
            return result

    def translate_one_box_chat(self, image_data: bytes | np.ndarray) -> dict[str, object]:
        image = self._read_image(image_data)
        with self._process_lock:
            self._ensure_models_loaded()
            started = time.perf_counter()
            ocr_results = self.ocr.ocr([image])
            original = ocr_results[0].get("text", "").strip() if ocr_results else ""
            translated = self._run_async(self._translate_batch([original]))
            return {
                "original": original,
                "translated": translated[0] if translated else "",
                "timings": round(time.perf_counter() - started, 4),
            }

    def translate_text(self, text: str) -> str:
        with self._process_lock:
            self._ensure_models_loaded()
            translated = self._run_async(self._translate_batch([text]))
            return translated[0] if translated else ""

    def detect_bubbles(
        self,
        image_data: bytes | np.ndarray,
        conf_threshold: float = 0.25,
    ) -> np.ndarray:
        image = self._read_image(image_data)
        with self._process_lock:
            self._ensure_models_loaded()
            with torch.inference_mode():
                boxes = self.detector.detect(image, conf_threshold)

            result = image.copy()
            for x1, y1, x2, y2 in boxes:
                cv2.rectangle(
                    result,
                    (int(x1), int(y1)),
                    (int(x2), int(y2)),
                    (0, 255, 0),
                    2,
                )
            return result

    def detect_bubbles_ocr(
        self,
        image_data: bytes | np.ndarray,
        conf_threshold: float = 0.25,
    ) -> np.ndarray:
        image = self._read_image(image_data)
        with self._process_lock:
            self._ensure_models_loaded()
            with torch.inference_mode():
                boxes = self.detector.detect(image, conf_threshold)

            bubbles = self._crop_bubbles(image, boxes)
            ocr_results = self.ocr.ocr(bubbles)
            result = image.copy()
            for box, ocr_result in zip(boxes, ocr_results, strict=False):
                x1, y1, x2, y2 = map(int, box)
                cv2.rectangle(result, (x1, y1), (x2, y2), (0, 255, 0), 2)
                text = ocr_result.get("text", "").strip()
                if text:
                    cv2.putText(
                        result,
                        text,
                        (x1 + 4, max(20, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (255, 255, 255),
                        2,
                        cv2.LINE_AA,
                    )
            return result

    def translate_comic_zip(
        self,
        zip_data: bytes,
        conf_threshold: float = 0.25,
    ) -> bytes:
        try:
            input_zip = ZipFile(BytesIO(zip_data), "r")
        except BadZipFile as exc:
            raise ValueError("Invalid ZIP file") from exc

        output_buffer = BytesIO()
        with self._process_lock, input_zip, ZipFile(
            output_buffer,
            "w",
            compression=ZIP_DEFLATED,
        ) as output_zip:
            self._ensure_models_loaded()
            for name in sorted(input_zip.namelist()):
                if name.endswith("/") or not name.lower().endswith(
                    (".jpg", ".jpeg", ".png", ".webp")
                ):
                    continue
                image = cv2.imdecode(
                    np.frombuffer(input_zip.read(name), np.uint8),
                    cv2.IMREAD_COLOR,
                )
                if image is None:
                    logger.warning("Skipping invalid image in ZIP: %s", name)
                    continue

                result = self._run_async(
                    self._process_one_image(image, conf_threshold)
                )
                extension = name.rsplit(".", 1)[-1].lower()
                extension = "jpeg" if extension == "jpg" else extension
                success, encoded = cv2.imencode(f".{extension}", result)
                if success:
                    output_zip.writestr(name, encoded.tobytes())

        return output_buffer.getvalue()

    def set_config(self, **updates) -> dict[str, object]:
        allowed = {
            "source_lang",
            "target_lang",
            "detect_model",
            "ocr_model",
            "inpaint_model",
            "translate_model",
        }
        unknown = updates.keys() - allowed
        if unknown:
            raise ValueError(f"Unknown configuration fields: {', '.join(sorted(unknown))}")

        model_fields = {"detect_model", "ocr_model", "inpaint_model", "translate_model"}
        enum_types = {
            "detect_model": BubbleDetectorType,
            "ocr_model": OCREngineType,
            "inpaint_model": InpainterType,
            "translate_model": TranslatorType,
            "source_lang": SourceLang,
            "target_lang": TargetLang,
        }

        with self._process_lock:
            changed_models = False
            for field, value in updates.items():
                if value is None:
                    continue
                enum_type = enum_types.get(field)
                if enum_type is not None and not isinstance(value, enum_type):
                    value = enum_type(value)
                if getattr(self.config, field) != value:
                    setattr(self.config, field, value)
                    changed_models = changed_models or field in model_fields

            if changed_models and self.models_loaded():
                self._unload_models()
                self.load_models()
            return asdict(self.config)

    def get_translate_system_prompt(self) -> str:
        return os.getenv("TRANSLATE_SYSTEM_PROMPT", "")

    def set_translate_system_prompt(self, prompt: str) -> str:
        with self._process_lock:
            os.environ["TRANSLATE_SYSTEM_PROMPT"] = prompt
        return prompt

    def health(self) -> dict[str, object]:
        gpu_memory = None
        if torch.cuda.is_available():
            gpu_memory = {
                "allocated_mb": round(torch.cuda.memory_allocated() / 1024 / 1024, 2),
                "reserved_mb": round(torch.cuda.memory_reserved() / 1024 / 1024, 2),
            }
        return {
            "status": "ok",
            "busy": self._process_lock.locked(),
            "gpu": gpu_memory,
            "models": {
                "detector": self.detector is not None,
                "ocr": self.ocr is not None,
                "translator": self.translator is not None,
                "inpainter": self.inpainter is not None,
            },
        }

    async def _unload_models_async(self) -> None:
        errors = []
        for model in (self.detector, self.ocr, self.translator, self.inpainter):
            try:
                await self._close_model(model)
            except Exception as exc:
                logger.exception("Model cleanup failed")
                errors.append(exc)

        self.detector = None
        self.ocr = None
        self.translator = None
        self.inpainter = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        if errors:
            raise errors[0]

    def _unload_models(self) -> None:
        with self._model_lock:
            logger.info("Unloading models...")
            self._run_async(self._unload_models_async())
            logger.info("Models unloaded")

    def unload_models(self) -> None:
        with self._process_lock:
            self._unload_models()

    def reload_models(self) -> None:
        with self._process_lock:
            self._unload_models()
            self.load_models()

    def close(self) -> None:
        self.unload_models()
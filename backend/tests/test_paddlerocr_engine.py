import sys
import types
import unittest
from unittest.mock import patch

import numpy as np

from backend.ocr_engine.paddlerocr_engine import PaddleOCREngine


class FakePaddleOCR:
    instances = []
    results = []

    def __init__(self, **options):
        self.options = options
        self.instances.append(self)

    def predict(self, image):
        return self.results


class PaddleOCREngineTests(unittest.TestCase):
    def setUp(self):
        FakePaddleOCR.instances.clear()
        FakePaddleOCR.results = []
        self.paddleocr_module = types.ModuleType("paddleocr")
        self.paddleocr_module.PaddleOCR = FakePaddleOCR
        self.paddleocr_patch = patch.dict(
            sys.modules,
            {"paddleocr": self.paddleocr_module},
        )
        self.paddleocr_patch.start()
        self.addCleanup(self.paddleocr_patch.stop)

    def test_selects_configurable_size_and_vertical_recognizer(self):
        engine = PaddleOCREngine(model_size="small", vertical_text=True)

        self.assertEqual(
            FakePaddleOCR.instances[0].options["text_detection_model_name"],
            "PP-OCRv6_small_det",
        )
        self.assertEqual(
            FakePaddleOCR.instances[0].options["text_recognition_model_name"],
            "PP-OCRv5_server_rec",
        )
        self.assertFalse(
            FakePaddleOCR.instances[0].options["use_textline_orientation"]
        )
        self.assertFalse(FakePaddleOCR.instances[0].options["enable_mkldnn"])
        engine.close()

    def test_returns_and_logs_text_polygons_and_font_size_from_predict_result(self):
        FakePaddleOCR.results = [
            {
                "res": {
                    "rec_texts": ["vertical"],
                    "dt_polys": [
                        [[1, 2], [13, 2], [13, 42], [1, 42]],
                    ],
                },
            },
        ]
        engine = PaddleOCREngine(vertical_text=False)

        with self.assertLogs("OCR_ENGINE", level="DEBUG") as captured:
            result = engine.ocr(np.zeros((50, 50, 3), dtype=np.uint8))

        self.assertEqual(result[0]["text"], "vertical")
        self.assertEqual(result[0]["font_size"], 12)
        self.assertEqual(len(result[0]["boxes"]), 1)
        self.assertRegex(captured.output[0], r"OCR completed in \d+\.\d+s: vertical")

    def test_rejects_unknown_model_size(self):
        with self.assertRaisesRegex(ValueError, "Unsupported PaddleOCR model size"):
            PaddleOCREngine(model_size="large")


if __name__ == "__main__":
    unittest.main()

import torch
import numpy as np
import cv2
import time
import logging
import os


logger = logging.getLogger("INPAINTER")

from backend.inpainting.inpainter import Inpainter
from simple_lama_inpainting import SimpleLama


class LamaInpaintor(Inpainter):

    def __init__(self, max_inpaint_size: int = 512):
        self.device = "cpu"
        self.max_inpaint_size = max(256, int(max_inpaint_size))

        cpu_count = os.cpu_count() or 1
        torch.set_num_threads(min(6, cpu_count))

        self.model = SimpleLama(device=self.device)

        print("LAMA model loaded on device:", self.device)

    # =========================================================
    # BASIC INPAINT
    # =========================================================

    def inpaint(self, image, mask):

        image = np.asarray(image, dtype=np.uint8)
        mask = np.asarray(mask, dtype=np.uint8)

        if mask.ndim == 3:
            mask = mask[:, :, 0]

        with torch.inference_mode():
            return self.model(image, mask)

    def _resize_for_inference(
        self,
        image: np.ndarray,
        mask: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, float]:
        height, width = image.shape[:2]
        longest_side = max(height, width)

        if longest_side <= self.max_inpaint_size:
            return image, mask, 1.0

        scale = self.max_inpaint_size / longest_side
        target_width = max(8, int(width * scale))
        target_height = max(8, int(height * scale))

        resized_image = cv2.resize(
            image,
            (target_width, target_height),
            interpolation=cv2.INTER_AREA,
        )
        resized_mask = cv2.resize(
            mask,
            (target_width, target_height),
            interpolation=cv2.INTER_NEAREST,
        )

        return resized_image, resized_mask, scale

    @staticmethod
    def _get_mask_bounds(
        mask: np.ndarray,
        context_ratio: float = 0.08,
    ) -> tuple[int, int, int, int] | None:
        points = cv2.findNonZero(mask)
        if points is None:
            return None

        x, y, width, height = cv2.boundingRect(points)
        context = int(
            max(
                12,
                min(width, height) * context_ratio,
            )
        )

        return (
            max(0, x - context),
            max(0, y - context),
            min(mask.shape[1], x + width + context),
            min(mask.shape[0], y + height + context),
        )

    # =========================================================
    # NORMALIZE POLYGON
    # =========================================================

    def _normalize_poly(self, pts):

        if pts is None:
            return None

        pts = np.array(pts)

        if pts.size == 0:
            return None

        pts = np.squeeze(pts)

        if pts.ndim == 1:
            pts = pts.reshape(-1, 2)

        if pts.shape[0] < 3:
            return None

        return pts.astype(np.int32)

    # =========================================================
    # CREATE LOCAL MASK
    # =========================================================

    def create_local_mask(
        self,
        crop_shape,
        local_boxes,
        pad=4,
    ):

        h, w = crop_shape[:2]

        mask = np.zeros((h, w), dtype=np.uint8)

        for pts in local_boxes:

            pts = self._normalize_poly(pts)

            if pts is None:
                continue

            x_min = max(0, np.min(pts[:, 0]) - pad)
            y_min = max(0, np.min(pts[:, 1]) - pad)

            x_max = min(w - 1, np.max(pts[:, 0]) + pad)
            y_max = min(h - 1, np.max(pts[:, 1]) + pad)

            expanded = np.array(
                [
                    [x_min, y_min],
                    [x_max, y_min],
                    [x_max, y_max],
                    [x_min, y_max],
                ],
                dtype=np.int32,
            )

            cv2.fillPoly(mask, [expanded], 255)

        # merge nearby text regions
        kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (5, 5),
        )

        mask = cv2.morphologyEx(
            mask,
            cv2.MORPH_CLOSE,
            kernel,
            iterations=2,
        )

        # small dilation
        mask = cv2.dilate(
            mask,
            np.ones((3, 3), np.uint8),
            iterations=1,
        )

        mask = (mask > 127).astype(np.uint8) * 255

        return mask

    # =========================================================
    # MAIN PIPELINE
    # =========================================================

    def inpaint_from_boxes(
        self,
        image,
        crop_boxes,
        ocr_results,
        pad=4,
        debug_dir=None,
    ):
        start_time = time.perf_counter()

        image = np.asarray(image, dtype=np.uint8)

        # IMPORTANT:
        # work directly on output
        output = image.copy()

        # =====================================================
        # LOOP
        # =====================================================

        for i, item in enumerate(ocr_results):

            if i >= len(crop_boxes):
                continue

            x1, y1, x2, y2 = map(
                int,
                crop_boxes[i],
            )

            # clamp
            x1 = max(0, x1)
            y1 = max(0, y1)

            x2 = min(output.shape[1], x2)
            y2 = min(output.shape[0], y2)

            if x2 <= x1 or y2 <= y1:
                continue

            # IMPORTANT:
            # use OUTPUT instead of IMAGE
            crop = output[y1:y2, x1:x2].copy()

            local_boxes = item.get("boxes") or []

            if len(local_boxes) == 0:
                continue

            # =================================================
            # CREATE MASK
            # =================================================

            mask = self.create_local_mask(
                crop.shape,
                local_boxes,
                pad=pad,
            )

            if not mask.any():
                continue

            bounds = self._get_mask_bounds(mask)
            if bounds is None:
                continue

            region_x1, region_y1, region_x2, region_y2 = bounds
            region_image = crop[
                region_y1:region_y2,
                region_x1:region_x2,
            ].copy()
            region_mask = mask[
                region_y1:region_y2,
                region_x1:region_x2,
            ].copy()

            # =================================================
            # INPAINT
            # =================================================

            inference_image, inference_mask, _ = (
                self._resize_for_inference(
                    region_image,
                    region_mask,
                )
            )

            inpainted_crop = self.inpaint(
                inference_image,
                inference_mask,
            )

            inpainted_region = np.asarray(
                inpainted_crop
            ).astype(np.uint8)

            region_height = region_y2 - region_y1
            region_width = region_x2 - region_x1

            if inpainted_region.shape[:2] != (
                region_height,
                region_width,
            ):
                inpainted_region = cv2.resize(
                    inpainted_region,
                    (region_width, region_height),
                    interpolation=cv2.INTER_LINEAR,
                )

            output[
                y1 + region_y1:y1 + region_y2,
                x1 + region_x1:x1 + region_x2,
            ] = inpainted_region

        elapsed = time.perf_counter() - start_time
        logger.info(
            "[LamaInpaintor] Inpainted in %.3fs",
            elapsed,
        )
        return output
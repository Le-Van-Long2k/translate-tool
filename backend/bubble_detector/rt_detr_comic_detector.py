import time
from typing import List, Tuple
import logging

import numpy as np
import torch
from PIL import Image

from backend.bubble_detector.bubble_detector import BubbleDetector

from transformers import (
    RTDetrImageProcessor,
    RTDetrV2ForObjectDetection,
)


logger = logging.getLogger("RTDETRComicDetector")


class RTDETRComicDetector(BubbleDetector):

    CLASSES = {
        0: "bubble",
        1: "text_bubble",
        2: "text_free",
    }

    def __init__(self):
        self.repo_id = "ogkalu/comic-text-and-bubble-detector"

        self.processor = None
        self.model = None

        self.device = "cpu"

    # ================================================================
    # MODEL
    # ================================================================

    def load_model(self):
        logger.info(
            f"[RT-DETR] Loading model: {self.repo_id}"
        )

        self.processor = RTDetrImageProcessor.from_pretrained(
            self.repo_id
        )

        self.model = RTDetrV2ForObjectDetection.from_pretrained(
            self.repo_id
        )

        self.model.to(self.device)
        self.model.eval()

        logger.info(
            f"[RT-DETR] Model loaded on {self.device}"
        )

    # ================================================================
    # GEOMETRY HELPERS
    # ================================================================

    @staticmethod
    def box_area(
        box: Tuple[int, int, int, int]
    ) -> int:
        """
        Diện tích box.
        """
        x1, y1, x2, y2 = box

        return max(0, x2 - x1) * max(
            0,
            y2 - y1
        )

    @staticmethod
    def overlap_area(
        box1: Tuple[int, int, int, int],
        box2: Tuple[int, int, int, int],
    ) -> int:
        """
        Diện tích phần giao nhau giữa 2 box.
        """

        x1, y1, x2, y2 = box1
        ox1, oy1, ox2, oy2 = box2

        overlap_x = max(
            0,
            min(x2, ox2) - max(x1, ox1)
        )

        overlap_y = max(
            0,
            min(y2, oy2) - max(y1, oy1)
        )

        return overlap_x * overlap_y

    @classmethod
    def coverage_ratio(
        cls,
        inner_box: Tuple[int, int, int, int],
        outer_box: Tuple[int, int, int, int],
    ) -> float:
        """
        Tính bao nhiêu % diện tích inner_box
        nằm bên trong outer_box.

        Ví dụ:

            inner_box nằm hoàn toàn trong outer_box
            -> 1.0

            80% inner_box nằm trong outer_box
            -> 0.8
        """

        inner_area = cls.box_area(inner_box)

        if inner_area <= 0:
            return 0.0

        overlap = cls.overlap_area(
            inner_box,
            outer_box
        )

        return overlap / inner_area

    # ================================================================
    # SAME CLASS FILTER
    # ================================================================

    def filter_same_class(
        self,
        items: List[dict],
        class_name: str,
        threshold: float = 0.90,
    ) -> List[dict]:
        """
        Remove same-class boxes when the intersection covers at least the
        configured fraction of the smaller box.

        For equal-area duplicates, keep the item with the higher score.
        """

        if len(items) <= 1:
            return items

        keep = [True] * len(items)

        for i in range(len(items)):

            if not keep[i]:
                continue

            small_box = items[i]["box"]

            small_area = self.box_area(
                small_box
            )

            if small_area <= 0:
                keep[i] = False
                continue

            for j in range(len(items)):

                if i == j:
                    continue

                if not keep[j]:
                    continue

                if not keep[i]:
                    break

                other_box = items[j]["box"]

                other_area = self.box_area(
                    other_box
                )

                if other_area < small_area:
                    continue

                overlap = self.overlap_area(
                    small_box,
                    other_box
                )

                if overlap <= 0:
                    continue

                coverage = overlap / small_area

                if coverage < threshold:
                    continue

                if other_area == small_area:
                    if (
                        items[i]["score"] > items[j]["score"]
                        or (
                            items[i]["score"] == items[j]["score"]
                            and i < j
                        )
                    ):
                        continue

                keep[i] = False

                logger.debug(
                    "[RT-DETR] Same-class duplicate removed: "
                    f"class={class_name} "
                    f"box={small_box} "
                    f"other={other_box} "
                    f"coverage={coverage:.2%} "
                    f"threshold={threshold:.2%}"
                )

                break

        return [
            item
            for item, should_keep in zip(
                items,
                keep
            )
            if should_keep
        ]

    # ================================================================
    # MIN SIZE FILTER
    # ================================================================

    def filter_min_size(
        self,
        items: List[dict],
        class_name: str,
        min_width: int = 15,
        min_height: int = 15,
    ) -> List[dict]:
        """
        Loại box có width hoặc height < 15.
        """

        filtered = []

        for item in items:

            x1, y1, x2, y2 = item["box"]

            width = x2 - x1
            height = y2 - y1

            if width < min_width or height < min_height:

                logger.debug(
                    "[RT-DETR] Remove small box: "
                    f"class={class_name} "
                    f"box={item['box']} "
                    f"size={width}x{height}"
                )

                continue

            filtered.append(item)

        return filtered

    # ================================================================
    # MERGE OVERLAPPING FINAL BOXES
    # ================================================================

    def merge_overlapping_items(
        self,
        items: List[dict],
        threshold: float = 0.80,
    ) -> List[dict]:
        """
        Merge boxes when their intersection covers the configured fraction
        of the smaller box (80% by default), regardless of their class.

        Transitive overlaps are merged into one component:
        A matches B and B matches C => merge A, B, C.
        """

        if len(items) <= 1:
            return items

        remaining = [dict(item) for item in items]
        merged = True

        while merged:
            merged = False

            for i in range(len(remaining)):
                for j in range(i + 1, len(remaining)):
                    box1 = remaining[i]["box"]
                    box2 = remaining[j]["box"]

                    smaller_area = min(
                        self.box_area(box1),
                        self.box_area(box2),
                    )

                    if smaller_area <= 0:
                        continue

                    overlap_ratio = (
                        self.overlap_area(box1, box2) / smaller_area
                    )

                    if overlap_ratio < threshold:
                        continue

                    x1 = min(box1[0], box2[0])
                    y1 = min(box1[1], box2[1])
                    x2 = max(box1[2], box2[2])
                    y2 = max(box1[3], box2[3])
                    merged_box = (x1, y1, x2, y2)

                    first = remaining[i]
                    second = remaining[j]
                    representative = (
                        first
                        if first["score"] >= second["score"]
                        else second
                    )

                    remaining[i] = {
                        **representative,
                        "box": merged_box,
                    }
                    del remaining[j]
                    merged = True
                    break

                if merged:
                    break

        return remaining

    # ================================================================
    # REMOVE TEXT INSIDE BUBBLE
    # ================================================================

    def filter_items_inside(
        self,
        items: List[dict],
        container_items: List[dict],
        item_class_name: str,
        container_class_name: str,
        threshold: float = 0.80,
    ) -> List[dict]:
        """
        Remove items covered by at least the threshold inside a container.
        """

        if not items or not container_items:
            return items

        container_boxes = [
            item["box"]
            for item in container_items
        ]

        filtered = []

        for item in items:

            item_box = item["box"]

            inside_container = False

            for container_box in container_boxes:

                coverage = self.coverage_ratio(
                    item_box,
                    container_box
                )

                if coverage >= threshold:

                    inside_container = True

                    logger.debug(
                        "[RT-DETR] Remove item inside container: "
                        f"class={item_class_name} "
                        f"item={item_box} "
                        f"container_class={container_class_name} "
                        f"container={container_box} "
                        f"coverage={coverage:.2%} "
                        f"threshold={threshold:.2%}"
                    )

                    break

            if not inside_container:
                filtered.append(item)

        return filtered

    def filter_containers_containing_items(
        self,
        container_items: List[dict],
        contained_items: List[dict],
        container_class_name: str,
        contained_class_name: str,
        threshold: float = 0.80,
    ) -> List[dict]:
        """
        Remove containers when a contained item is covered by the threshold.
        """

        if not container_items or not contained_items:
            return container_items

        filtered = []

        for container_item in container_items:
            container_box = container_item["box"]
            contains_item = False

            for contained_item in contained_items:
                contained_box = contained_item["box"]
                coverage = self.coverage_ratio(
                    contained_box,
                    container_box,
                )

                if coverage >= threshold:
                    contains_item = True
                    logger.debug(
                        "[RT-DETR] Remove container containing item: "
                        f"container_class={container_class_name} "
                        f"container={container_box} "
                        f"item_class={contained_class_name} "
                        f"item={contained_box} "
                        f"coverage={coverage:.2%} "
                        f"threshold={threshold:.2%}"
                    )
                    break

            if not contains_item:
                filtered.append(container_item)

        return filtered

    # ================================================================
    # DETECT
    # ================================================================

    def detect(
        self,
        image_path: str,
        conf: float = 0.2,
    ) -> List[Tuple[int, int, int, int]]:
        conf = 0.2 # allways use 0.2 for RT-DETR comic detector

        # ------------------------------------------------------------
        # Model
        # ------------------------------------------------------------

        if self.model is None:
            self.load_model()

        start_time = time.time()

        # ------------------------------------------------------------
        # Load image
        # ------------------------------------------------------------

        if isinstance(image_path, np.ndarray):

            image = Image.fromarray(
                image_path
            ).convert("RGB")

        else:

            image = Image.open(
                image_path
            ).convert("RGB")

        image_width = image.width
        image_height = image.height

        logger.debug(
            "[RT-DETR] Image size: "
            f"{image_width}x{image_height}"
        )

        # ------------------------------------------------------------
        # Preprocess
        # ------------------------------------------------------------

        inputs = self.processor(
            images=image,
            return_tensors="pt",
        )

        inputs = {
            key: value.to(self.device)
            for key, value in inputs.items()
        }

        # ------------------------------------------------------------
        # Inference
        # ------------------------------------------------------------

        with torch.inference_mode():

            outputs = self.model(
                **inputs
            )

        # ------------------------------------------------------------
        # Post process
        # ------------------------------------------------------------

        target_sizes = torch.tensor(
            [[image_height, image_width]],
            device=self.device,
        )

        results = (
            self.processor
            .post_process_object_detection(
                outputs,
                target_sizes=target_sizes,
                threshold=conf,
            )[0]
        )

        # ============================================================
        # 1. COLLECT RAW DETECTIONS
        # ============================================================

        detected_items = []

        logger.debug(
            "========== RT-DETR DETECTIONS =========="
        )

        for score, label, box in zip(
            results["scores"],
            results["labels"],
            results["boxes"],
        ):

            class_id = label.item()

            class_name = self.CLASSES.get(
                class_id,
                f"unknown_{class_id}"
            )

            score_value = float(score)

            raw_x1, raw_y1, raw_x2, raw_y2 = (
                box.tolist()
            )

            x1 = int(raw_x1)
            y1 = int(raw_y1)
            x2 = int(raw_x2)
            y2 = int(raw_y2)

            logger.debug(
                f"class={class_name:<12} "
                f"id={class_id} "
                f"score={score_value:.4f} "
                f"raw_box="
                f"({x1}, {y1}, {x2}, {y2})"
            )

            # --------------------------------------------------------
            # Only 3 supported classes
            # --------------------------------------------------------

            if class_id not in (0, 1, 2):
                logger.debug(
                    "[RT-DETR] Ignore unknown class: "
                    f"id={class_id}"
                )
                continue

            # --------------------------------------------------------
            # Clamp coordinates
            # --------------------------------------------------------

            x1 = max(
                0,
                min(x1, image_width)
            )

            y1 = max(
                0,
                min(y1, image_height)
            )

            x2 = max(
                0,
                min(x2, image_width)
            )

            y2 = max(
                0,
                min(y2, image_height)
            )

            # --------------------------------------------------------
            # Invalid box
            # --------------------------------------------------------

            if x2 <= x1 or y2 <= y1:

                logger.debug(
                    "[RT-DETR] Ignore invalid box: "
                    f"({x1}, {y1}, {x2}, {y2})"
                )

                continue

            detected_items.append(
                {
                    "class_id": class_id,
                    "class_name": class_name,
                    "box": (x1, y1, x2, y2),
                    "score": score_value,
                }
            )

        # ============================================================
        # 2. SPLIT 3 CLASSES
        # ============================================================

        bubble_items = [
            item
            for item in detected_items
            if item["class_id"] == 0
        ]

        text_bubble_items = [
            item
            for item in detected_items
            if item["class_id"] == 1
        ]

        text_free_items = [
            item
            for item in detected_items
            if item["class_id"] == 2
        ]

        logger.debug(
            "[RT-DETR] Raw classes: "
            f"bubble={len(bubble_items)}, "
            f"text_bubble={len(text_bubble_items)}, "
            f"text_free={len(text_free_items)}"
        )

        # ============================================================
        # 3. SAME CLASS DUPLICATE FILTER (90%)
        # ============================================================

        bubble_items = self.filter_same_class(
            bubble_items,
            class_name="bubble",
            threshold=0.90,
        )

        text_bubble_items = self.filter_same_class(
            text_bubble_items,
            class_name="text_bubble",
            threshold=0.90,
        )

        text_free_items = self.filter_same_class(
            text_free_items,
            class_name="text_free",
            threshold=0.90,
        )

        logger.debug(
            "[RT-DETR] After same-class filter: "
            f"bubble={len(bubble_items)}, "
            f"text_bubble={len(text_bubble_items)}, "
            f"text_free={len(text_free_items)}"
        )

        # ============================================================
        # 4. SPECIAL BUBBLE FILTER
        #
        # Remove text covered >=90% by a bubble.
        # If text_free is covered by text_bubble, remove text_bubble.
        #
        # bubble luôn giữ
        # ============================================================

        text_bubble_items = self.filter_items_inside(
            items=text_bubble_items,
            container_items=bubble_items,
            item_class_name="text_bubble",
            container_class_name="bubble",
            threshold=0.90,
        )

        text_free_items = self.filter_items_inside(
            items=text_free_items,
            container_items=bubble_items,
            item_class_name="text_free",
            container_class_name="bubble",
            threshold=0.90,
        )

        text_bubble_items = self.filter_containers_containing_items(
            container_items=text_bubble_items,
            contained_items=text_free_items,
            container_class_name="text_bubble",
            contained_class_name="text_free",
            threshold=0.90,
        )

        logger.debug(
            "[RT-DETR] After bubble filter: "
            f"bubble={len(bubble_items)}, "
            f"text_bubble={len(text_bubble_items)}, "
            f"text_free={len(text_free_items)}"
        )

        # ============================================================
        # 5. MINIMUM SIZE FILTER
        #
        # width < 15 OR height < 15 -> remove
        # ============================================================

        bubble_items = self.filter_min_size(
            bubble_items,
            class_name="bubble",
            min_width=15,
            min_height=15,
        )

        text_bubble_items = self.filter_min_size(
            text_bubble_items,
            class_name="text_bubble",
            min_width=15,
            min_height=15,
        )

        text_free_items = self.filter_min_size(
            text_free_items,
            class_name="text_free",
            min_width=15,
            min_height=15,
        )

        logger.debug(
            "[RT-DETR] After minimum-size filter: "
            f"bubble={len(bubble_items)}, "
            f"text_bubble={len(text_bubble_items)}, "
            f"text_free={len(text_free_items)}"
        )

        # ============================================================
        # 6. FINAL MERGE
        #
        # Từ đây không còn phân biệt class.
        # ============================================================

        final_items = (
            bubble_items
            + text_bubble_items
            + text_free_items
        )

        original_final_count = len(final_items)
        final_items = self.merge_overlapping_items(
            final_items
        )

        if len(final_items) < original_final_count:
            logger.debug(
                "[RT-DETR] Merged overlapping cross-class boxes: "
                f"{original_final_count} -> {len(final_items)}"
            )

        final_boxes = [
            item["box"]
            for item in final_items
        ]

        # ============================================================
        # FINAL LOG
        # ============================================================

        logger.debug(
            "========== RT-DETR FINAL =========="
        )

        for index, item in enumerate(
            final_items,
            start=1,
        ):

            logger.debug(
                f"[RT-DETR] FINAL #{index}: "
                f"class={item['class_name']} "
                f"score={item['score']:.4f} "
                f"box={item['box']}"
            )

        elapsed = time.time() - start_time

        logger.info(
            "RT-DETR Detection completed "
            f"in {elapsed:.3f} seconds | "
            f"bubble={len(bubble_items)}, "
            f"text_bubble={len(text_bubble_items)}, "
            f"text_free={len(text_free_items)}, "
            f"total={len(final_boxes)}"
        )

        return final_boxes

    # ================================================================
    # CLOSE
    # ================================================================

    def close(self) -> None:

        if self.model is not None:

            del self.model
            self.model = None

        self.processor = None

        logger.debug(
            "RT-DETR detector closed"
        )

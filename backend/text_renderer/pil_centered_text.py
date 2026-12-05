import logging
import os
import re
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.text_renderer.text_renderer import TextRenderer


logger = logging.getLogger("TEXT_RENDERER")


class PILCenteredTextRenderer(TextRenderer):
    """
    Render text centered inside a rectangular box.

    Goals:
    - Prefer Roboto-Medium.ttf, with a loadable system-font fallback.
    - Find the largest font size that fits the whole text.
    - Break lines naturally using dynamic programming.
    - Validate the actual rendered bounding boxes, including stroke.
    - Support Vietnamese, Latin, Chinese, Japanese and Korean text.

    The renderer searches font sizes from large to small. This is intentional:
    line wrapping is discrete, so fit is not guaranteed to be perfectly
    monotonic with font size; descending search guarantees the first valid
    result is the largest size tested.
    """

    def __init__(
        self,
        font_path: str | None = None,
        padding_ratio: float = 0.04,
        line_spacing_ratio: float = 0.12,
        min_font_size: int = 6,
        max_font_size: int | None = None,
        stroke_ratio: float = 1 / 12,
        fill: tuple[int, int, int] = (20, 20, 20),
        stroke_fill: tuple[int, int, int] = (255, 255, 255),
    ):
        if font_path is None:
            if os.name == "nt":
                windows_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
                candidates = (
                    windows_dir / "Fonts" / "arial.ttf",
                )
                font_path = next(
                    (str(candidate) for candidate in candidates if candidate.is_file()),
                    None,
                )
            else:
                font_path = None

        if font_path is None:
            font_path = self._find_default_font()

        self.font_path = str(font_path)

        if not Path(self.font_path).is_file():
            raise FileNotFoundError(
                f"Font file does not exist: {self.font_path}"
            )

        self.padding_ratio = max(0.0, min(float(padding_ratio), 0.20))
        self.line_spacing_ratio = max(0.0, float(line_spacing_ratio))
        self.min_font_size = max(1, int(min_font_size))
        self.max_font_size = (
            int(max_font_size) if max_font_size is not None else None
        )
        self.stroke_ratio = max(0.0, float(stroke_ratio))
        self.fill = fill
        self.stroke_fill = stroke_fill

        self._font_cache: dict[int, ImageFont.FreeTypeFont] = {}

        logger.info(
            "PILCenteredTextRenderer initialized with font: %s",
            self.font_path,
        )

    @staticmethod
    def _find_default_font() -> str:
        for font_name in ("DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
            try:
                font_path = ImageFont.truetype(font_name, 12).path
                if font_path:
                    return str(font_path)
            except OSError:
                continue

        raise FileNotFoundError("No loadable TrueType font was found")

    # ============================================================
    # FONT
    # ============================================================

    def _load_font(self, size: int):
        size = max(1, int(size))

        if size not in self._font_cache:
            self._font_cache[size] = ImageFont.truetype(
                self.font_path,
                size,
            )

        return self._font_cache[size]

    # ============================================================
    # CHARACTER CLASSIFICATION
    # ============================================================

    @staticmethod
    def _is_cjk(char: str) -> bool:
        code = ord(char)

        return (
            0x4E00 <= code <= 0x9FFF       # CJK Unified Ideographs
            or 0x3400 <= code <= 0x4DBF    # CJK Extension A
            or 0x20000 <= code <= 0x2FA1F  # CJK supplementary
            or 0x3040 <= code <= 0x309F    # Hiragana
            or 0x30A0 <= code <= 0x30FF    # Katakana
            or 0x31F0 <= code <= 0x31FF    # Katakana extensions
            or 0xAC00 <= code <= 0xD7AF    # Hangul syllables
            or 0x1100 <= code <= 0x11FF    # Hangul Jamo
            or 0xA960 <= code <= 0xA97F    # Hangul Jamo Extended-A
            or 0xD7B0 <= code <= 0xD7FF    # Hangul Jamo Extended-B
            or 0xFF00 <= code <= 0xFFEF    # Full-width forms
            or 0x3000 <= code <= 0x303F    # CJK symbols and punctuation
        )

    @staticmethod
    def _is_closing_punctuation(char: str) -> bool:
        return char in (
            "、。！，．？：；」』】）》〉〕］｝〗〙〛"
            ")]}>%％…"
        )

    @staticmethod
    def _is_opening_punctuation(char: str) -> bool:
        return char in (
            "「『【（〔［｛〈《〖〘〚"
            "([{<"
        )

    # ============================================================
    # TOKENIZATION
    # ============================================================

    def _tokenize(self, text: str) -> list[tuple[str, bool]]:
        """
        Return (token, has_space_before).

        Latin words stay together. CJK characters are breakable individually.
        Punctuation is retained with its text and receives line-break penalties
        where a break would look unnatural.
        """
        text = re.sub(r"\s+", " ", text.strip())

        if not text:
            return []

        tokens: list[tuple[str, bool]] = []
        i = 0
        pending_space = False

        while i < len(text):
            char = text[i]

            if char.isspace():
                pending_space = True
                i += 1
                continue

            if self._is_cjk(char):
                tokens.append((char, pending_space))
                pending_space = False
                i += 1
                continue

            # Keep Latin words, numbers and adjacent Latin punctuation together.
            j = i
            while j < len(text):
                current = text[j]
                if current.isspace() or self._is_cjk(current):
                    break
                j += 1

            token = text[i:j]
            tokens.append((token, pending_space))
            pending_space = False
            i = j

        return tokens

    # ============================================================
    # TEXT MEASUREMENT
    # ============================================================

    @staticmethod
    def _text_bbox(
        draw: ImageDraw.ImageDraw,
        text: str,
        font,
        stroke_width: int = 0,
    ) -> tuple[int, int, int, int]:
        return draw.textbbox(
            (0, 0),
            text,
            font=font,
            stroke_width=stroke_width,
        )

    @classmethod
    def _text_width(
        cls,
        draw: ImageDraw.ImageDraw,
        text: str,
        font,
        stroke_width: int = 0,
    ) -> int:
        if not text:
            return 0

        bbox = cls._text_bbox(
            draw,
            text,
            font,
            stroke_width,
        )
        return max(0, bbox[2] - bbox[0])

    def _stroke_width(self, font_size: int) -> int:
        if self.stroke_ratio <= 0:
            return 0
        return max(1, int(font_size * self.stroke_ratio))

    # ============================================================
    # NATURAL LINE BREAKING - DYNAMIC PROGRAMMING
    # ============================================================

    def _expand_oversized_tokens(
        self,
        tokens: list[tuple[str, bool]],
        draw,
        font,
        max_width: int,
        stroke_width: int,
    ) -> list[tuple[str, bool]]:
        """
        Split a token character-by-character only when the whole token cannot
        fit on an otherwise empty line. This prevents long URLs/words from
        overflowing the box.
        """
        expanded: list[tuple[str, bool]] = []

        for token, space_before in tokens:
            if self._text_width(
                draw, token, font, stroke_width
            ) <= max_width:
                expanded.append((token, space_before))
                continue

            for index, char in enumerate(token):
                expanded.append(
                    (char, space_before if index == 0 else False)
                )

        return expanded

    def _join_tokens(
        self,
        tokens: list[tuple[str, bool]],
        start: int,
        end: int,
    ) -> str:
        parts = []

        for index in range(start, end):
            token, has_space_before = tokens[index]

            if index > start and has_space_before:
                parts.append(" ")

            parts.append(token)

        return "".join(parts)

    def _break_penalty(
        self,
        line: str,
        next_token: str | None,
    ) -> float:
        """
        Penalize visually awkward breaks:
        - a line beginning with closing punctuation
        - a line ending with opening punctuation
        """
        penalty = 0.0

        if line and self._is_opening_punctuation(line[-1]):
            penalty += 10000.0

        if next_token and self._is_closing_punctuation(next_token[0]):
            penalty += 10000.0

        return penalty

    def _line_break_cost(
        self,
        line: str,
        width: int,
        max_width: int,
        is_last_line: bool,
        next_token: str | None,
    ) -> float:
        remaining = max(0, max_width - width)
        ratio = remaining / max(max_width, 1)

        # The last line is naturally allowed to be shorter.
        raggedness_weight = 0.28 if is_last_line else 1.0
        cost = raggedness_weight * (ratio ** 2)

        # Avoid a very short orphan line when another layout is available.
        if not is_last_line and width < max_width * 0.28:
            cost += 0.35

        # A break after sentence punctuation is usually a natural place.
        if line and line[-1] in ".!?。！？":
            cost -= 0.035
        elif line and line[-1] in ",;:，、；：":
            cost -= 0.015

        cost += self._break_penalty(line, next_token)

        return cost

    def wrap_text_natural(
        self,
        draw,
        text: str,
        font,
        max_width: int,
        stroke_width: int = 0,
    ) -> list[str]:
        """
        Dynamic-programming line breaker.

        It minimizes line raggedness while preserving words and allowing
        character-level breaks for CJK. It also avoids common CJK punctuation
        breaks.
        """
        tokens = self._tokenize(text)

        if not tokens:
            return []

        tokens = self._expand_oversized_tokens(
            tokens,
            draw,
            font,
            max_width,
            stroke_width,
        )

        count = len(tokens)

        # dp[i] = minimum cost to lay out tokens[i:].
        dp = [float("inf")] * (count + 1)
        next_break = [-1] * (count + 1)
        dp[count] = 0.0

        for start in range(count - 1, -1, -1):
            for end in range(start + 1, count + 1):
                line = self._join_tokens(tokens, start, end)

                width = self._text_width(
                    draw,
                    line,
                    font,
                    stroke_width,
                )

                if width > max_width:
                    break

                is_last = end == count
                next_token = (
                    tokens[end][0] if end < count else None
                )

                cost = self._line_break_cost(
                    line=line,
                    width=width,
                    max_width=max_width,
                    is_last_line=is_last,
                    next_token=next_token,
                )

                total_cost = cost + dp[end]

                if total_cost < dp[start]:
                    dp[start] = total_cost
                    next_break[start] = end

        if next_break[0] == -1:
            # Defensive fallback; oversized tokens should already be split.
            return [token for token, _ in tokens]

        lines = []
        index = 0

        while index < count:
            end = next_break[index]

            if end <= index:
                return [token for token, _ in tokens]

            lines.append(
                self._join_tokens(tokens, index, end).strip()
            )
            index = end

        return lines

    # Keep the old method name for compatibility with code that may call it.
    def wrap_text_pixel(
        self,
        draw,
        text: str,
        font,
        max_width: int,
    ) -> list[str]:
        return self.wrap_text_natural(
            draw=draw,
            text=text,
            font=font,
            max_width=max_width,
            stroke_width=0,
        )

    # ============================================================
    # LAYOUT VALIDATION
    # ============================================================

    def _measure_layout(
        self,
        draw,
        lines: list[str],
        font,
        line_spacing: int,
        stroke_width: int,
    ) -> dict | None:
        """
        Measure the actual ink bounding box for each line, including stroke.
        """
        if not lines:
            return None

        line_metrics = []
        total_height = 0
        max_line_width = 0

        for line in lines:
            bbox = self._text_bbox(
                draw,
                line,
                font,
                stroke_width,
            )

            line_width = max(0, bbox[2] - bbox[0])
            line_height = max(0, bbox[3] - bbox[1])

            if line_width <= 0 or line_height <= 0:
                return None

            line_metrics.append(
                {
                    "text": line,
                    "bbox": bbox,
                    "width": line_width,
                    "height": line_height,
                }
            )

            total_height += line_height
            max_line_width = max(max_line_width, line_width)

        total_height += max(0, len(lines) - 1) * line_spacing

        return {
            "line_metrics": line_metrics,
            "total_height": total_height,
            "max_line_width": max_line_width,
        }

    def _find_layout_for_size(
        self,
        draw,
        text: str,
        font,
        max_width: int,
        max_height: int,
        font_size: int,
    ) -> dict | None:
        stroke_width = self._stroke_width(font_size)
        line_spacing = max(
            0,
            int(round(font_size * self.line_spacing_ratio)),
        )

        lines = self.wrap_text_natural(
            draw=draw,
            text=text,
            font=font,
            max_width=max_width,
            stroke_width=stroke_width,
        )

        if not lines:
            return None

        metrics = self._measure_layout(
            draw=draw,
            lines=lines,
            font=font,
            line_spacing=line_spacing,
            stroke_width=stroke_width,
        )

        if metrics is None:
            return None

        if metrics["max_line_width"] > max_width:
            return None

        if metrics["total_height"] > max_height:
            return None

        metrics.update(
            {
                "font": font,
                "font_size": font_size,
                "lines": lines,
                "line_spacing": line_spacing,
                "stroke_width": stroke_width,
            }
        )

        return metrics

    def _find_largest_fitting_layout(
        self,
        draw,
        text: str,
        max_width: int,
        max_height: int,
        requested_font_size: int,
    ) -> dict | None:
        """
        Descending search: the first valid layout is the largest fitting size.
        """
        upper_bound = max(
            int(requested_font_size * 1.5),
            max_height,
        )

        if self.max_font_size is not None:
            upper_bound = min(upper_bound, self.max_font_size)

        upper_bound = max(self.min_font_size, upper_bound)

        for size in range(
            upper_bound,
            self.min_font_size - 1,
            -1,
        ):
            try:
                font = self._load_font(size)
            except OSError:
                logger.exception(
                    "Cannot load font: %s",
                    self.font_path,
                )
                return None

            layout = self._find_layout_for_size(
                draw=draw,
                text=text,
                font=font,
                max_width=max_width,
                max_height=max_height,
                font_size=size,
            )

            if layout is not None:
                return layout

        return None

    # ============================================================
    # RENDER
    # ============================================================

    def draw_text_in_box(
        self,
        image: np.ndarray,
        text: str,
        box: tuple[int, int, int, int],
        font_size: int,
    ) -> np.ndarray:
        start_time = time.perf_counter()

        if image is None or not text or not text.strip():
            return image

        if len(box) != 4:
            logger.warning("Invalid text box: %s", box)
            return image

        x1, y1, x2, y2 = map(int, box)

        image_h, image_w = image.shape[:2]

        # Clamp the box to image boundaries.
        x1 = max(0, min(x1, image_w))
        x2 = max(0, min(x2, image_w))
        y1 = max(0, min(y1, image_h))
        y2 = max(0, min(y2, image_h))

        box_width = x2 - x1
        box_height = y2 - y1

        if box_width < 2 or box_height < 2:
            return image

        # Reserve a small safety margin so text does not touch the box edge.
        padding_x = int(round(box_width * self.padding_ratio))
        padding_y = int(round(box_height * self.padding_ratio))

        available_width = box_width - 2 * padding_x
        available_height = box_height - 2 * padding_y

        if available_width <= 0 or available_height <= 0:
            return image

        try:
            pil_image = Image.fromarray(image)
        except Exception:
            logger.exception("Cannot convert input image to PIL")
            return image

        draw = ImageDraw.Draw(pil_image)

        layout = self._find_largest_fitting_layout(
            draw=draw,
            text=text,
            max_width=available_width,
            max_height=available_height,
            requested_font_size=max(1, int(font_size)),
        )

        if layout is None:
            logger.warning(
                "Text does not fit box %s even at minimum font size %s",
                box,
                self.min_font_size,
            )
            return image

        # Vertically center the complete block using measured ink bounds.
        total_height = layout["total_height"]
        current_y = (
            y1
            + padding_y
            + (available_height - total_height) // 2
        )

        for metric in layout["line_metrics"]:
            line = metric["text"]
            bbox = metric["bbox"]
            line_width = metric["width"]
            line_height = metric["height"]

            # Center the actual glyph bounding box, not just its advance width.
            target_left = (
                x1
                + padding_x
                + (available_width - line_width) // 2
            )

            # textbbox may have a non-zero/negative left or top offset.
            draw_x = target_left - bbox[0]
            draw_y = current_y - bbox[1]

            draw.text(
                (draw_x, draw_y),
                line,
                fill=self.fill,
                font=layout["font"],
                stroke_width=layout["stroke_width"],
                stroke_fill=self.stroke_fill,
            )

            current_y += line_height + layout["line_spacing"]

        elapsed = time.perf_counter() - start_time

        logger.info(
            "[PILCenteredTextRenderer] font=%d lines=%d time=%.3fs",
            layout["font_size"],
            len(layout["lines"]),
            elapsed,
        )

        return np.asarray(pil_image)

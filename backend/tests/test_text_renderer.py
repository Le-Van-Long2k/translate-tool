import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.text_renderer.pil_centered_text import PILCenteredTextRenderer


@pytest.mark.skipif(os.name != "nt", reason="Windows system font test")
def test_default_renderer_uses_loadable_windows_font():
    renderer = PILCenteredTextRenderer()

    assert Path(renderer.font_path).name in {"Roboto-Medium.ttf", "segoeui.ttf"}
    ImageFont.truetype(renderer.font_path, 16)


@pytest.mark.skipif(os.name != "nt", reason="Windows system font test")
def test_narrow_wrap_uses_more_lines():
    font_path = str(Path(os.environ["WINDIR"]) / "Fonts" / "segoeui.ttf")
    renderer = PILCenteredTextRenderer(font_path=font_path)
    image = Image.new("RGB", (200, 200), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 20)

    normal_lines = renderer.wrap_text_pixel(
        draw,
        "This is a translated sentence",
        font,
        120,
    )
    narrow_lines = renderer.wrap_text_pixel(
        draw,
        "This is a translated sentence",
        font,
        60,
    )

    assert len(narrow_lines) > len(normal_lines)


@pytest.mark.skipif(os.name != "nt", reason="Windows system font test")
def test_layout_metrics_report_box_usage():
    font_path = str(Path(os.environ["WINDIR"]) / "Fonts" / "segoeui.ttf")
    renderer = PILCenteredTextRenderer(font_path=font_path)
    image = np.full((200, 200, 3), 255, dtype=np.uint8)

    rendered = renderer.draw_text_in_box(
        image,
        "Hello world",
        (20, 20, 180, 180),
        24,
    )

    assert rendered.shape == image.shape
    assert not np.array_equal(rendered, image)

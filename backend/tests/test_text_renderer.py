import os
from pathlib import Path

import pytest
from PIL import ImageFont

from backend.text_renderer.pil_centered_text import PILCenteredTextRenderer


@pytest.mark.skipif(os.name != "nt", reason="Windows system font test")
def test_default_renderer_uses_loadable_windows_font():
    renderer = PILCenteredTextRenderer()

    assert Path(renderer.font_path).name == "segoeui.ttf"
    ImageFont.truetype(renderer.font_path, 16)

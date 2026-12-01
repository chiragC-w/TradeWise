import base64
import io
import runpy
from pathlib import Path

import pytest
from PIL import Image

HERE = Path(__file__).parent
encode = runpy.run_path(str(HERE.parent / "desktop/crop.py"))["encode_preview"]


def test_selected_chart_preview_roundtrip():
    with Image.open(HERE / "fixtures/chart.png") as source:
        preview = Image.open(io.BytesIO(base64.b64decode(encode(source))))
        assert preview.format == "PNG"
        assert preview.size == source.size
        assert preview.tobytes() == source.tobytes()
        with pytest.raises(ValueError, match="larger"):
            encode(source.crop((1, 1, 12, 12)))

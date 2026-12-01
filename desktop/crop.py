"""Capture only the selected bounding box and pipe the preview directly to Electron."""

import base64
import ctypes
import io
import sys

from PIL import ImageGrab

def encode_preview(crop):
    if min(crop.size) < 24:
        raise ValueError("Select a larger chart area.")
    crop.thumbnail((960, 540))
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    ctypes.windll.dwmapi.DwmFlush()
    try:
        crop = ImageGrab.grab(bbox=tuple(map(int, sys.argv[1:])), all_screens=True)
    except OSError:
        sys.exit(2)
    sys.stdout.write(encode_preview(crop))

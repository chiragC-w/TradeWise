"""Capture only the selected bounding box and pipe the preview directly to Electron."""

import asyncio
import base64
import ctypes
import io
import json
import sys
from ctypes import wintypes

from PIL import ImageGrab


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


def monitor_bbox(box):
    # A rounded display size in DIPs can differ by a pixel from the native mode.
    # Confirm the final exclusive right/bottom edges against Windows itself.
    left, top, right, bottom = box
    user = ctypes.windll.user32
    locate = user.MonitorFromPoint
    locate.argtypes = [wintypes.POINT, wintypes.DWORD]
    locate.restype = wintypes.HANDLE
    handle = locate(wintypes.POINT(left, top), 0)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    if not handle or not user.GetMonitorInfoW(wintypes.HANDLE(handle), ctypes.byref(info)):
        raise OSError("Selected display is unavailable")
    rect = info.monitor
    if right > rect.right + 1 or bottom > rect.bottom + 1:
        raise OSError("Selected region crosses displays")
    return left, top, min(right, rect.right), min(bottom, rect.bottom)


def encode_preview(crop):
    if min(crop.size) < 24:
        raise ValueError("Select a larger chart area.")
    crop.thumbnail((960, 540))
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def chart_header(image):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine

    engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        return ""
    header = image.crop((0, 0, image.width, min(150, image.height)))
    header.thumbnail((OcrEngine.max_image_dimension, 150))
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        header.convert("L").tobytes(), BitmapPixelFormat.GRAY8, *header.size
    )
    result = await engine.recognize_async(bitmap)
    return result.text[:500]


if __name__ == "__main__":
    # Set the capturing thread explicitly even if a manifest fixed process awareness.
    if not ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
        sys.exit("Could not enable per-monitor DPI awareness.")
    ctypes.windll.dwmapi.DwmFlush()
    try:
        crop = ImageGrab.grab(bbox=monitor_bbox(tuple(map(int, sys.argv[1:]))), all_screens=True)
    except OSError:
        sys.exit(2)
    try:
        header = asyncio.run(chart_header(crop))
    except (ImportError, OSError, RuntimeError, ValueError):
        header = ""
    sys.stdout.write(
        json.dumps({"url": "data:image/png;base64," + encode_preview(crop), "header": header})
    )

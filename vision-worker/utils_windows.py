"""
utils_windows.py - Screen capture utilities using mss library.
Reconstructed from bytecode (Python 3.11).
"""
import mss
import mss.tools
from PIL import Image
import threading


def capture_region(region, output_filename, lock):
    """
    Captura e salva em arquivo (Modo Legado / Debug).
    region: dict {'top':, 'left':, 'width':, 'height':}
    """
    if lock:
        with lock:
            _do_capture_file(region, output_filename)
    else:
        _do_capture_file(region, output_filename)


def _do_capture_file(region, filename):
    with mss.mss() as sct:
        sct_img = sct.grab(region)
        mss.tools.to_png(sct_img.rgb, sct_img.size, output=filename)


def capture_to_pil(region, lock):
    """
    Captura e retorna objeto PIL Image (Modo Memória - Rápido).
    """
    return _do_capture_mem(region)


def _do_capture_mem(region):
    with mss.mss() as sct:
        sct_img = sct.grab(region)
        img = Image.frombytes('RGB', sct_img.size, sct_img.bgra, 'raw', 'BGRX')
        return img

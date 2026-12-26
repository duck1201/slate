"""Refaz, a partir de icones/slate.svg, o ícone do Windows e as imagens do instalador. Precisa de python3-gi e Pillow."""

import io
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
from PIL import Image

HERE = Path(__file__).resolve().parent
MARK = HERE.parent / "icones/slate.svg"


def drawn(size):
    pixels = GdkPixbuf.Pixbuf.new_from_file_at_size(str(MARK), size, size)
    return Image.open(io.BytesIO(pixels.save_to_bufferv("png", [], [])[1])).convert("RGBA")


def sheet(size, ground, mark):
    """Uma folha lisa com a marca no meio."""
    whole = Image.new("RGBA", size, ground)
    whole.alpha_composite(drawn(mark), ((size[0] - mark) // 2, (size[1] - mark) // 2))
    return whole.convert("RGB")


sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]  # cada um desenhado do SVG: reduzir o grande borraria o de 16
images = [drawn(size) for size in sizes]
images[-1].save(
    HERE.parent / "icones/slate.ico", sizes=[(size, size) for size in sizes], append_images=images[:-1], bitmap_format="bmp"
)
for scale in (1, 2):
    sheet((164 * scale, 314 * scale), "#0d0d0d", 104 * scale).save(HERE / f"instalador-{scale}x.bmp")
    sheet((55 * scale, 55 * scale), "#ffffff", 50 * scale).save(HERE / f"instalador-canto-{scale}x.bmp")

"""Turns a photo into a small one-page PDF, so the rest of the app only knows PDFs."""

import warnings
from io import BytesIO

from PIL import Image, ImageOps

LONGEST = 2200  # enough to read small print
MAX_PIXELS = 60_000_000


class NotAPicture(Exception):
    pass


def is_picture(content: bytes) -> bool:
    return content.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))


def to_pdf(content: bytes) -> bytes:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            picture = Image.open(BytesIO(content), formats=["JPEG", "PNG"])
        # The size is known before the pixels are unpacked, so a trap file stops here.
        if picture.width * picture.height > MAX_PIXELS:
            raise NotAPicture
        picture.draft("RGB", (LONGEST, LONGEST))  # unpack a large JPEG at a smaller size
        picture = ImageOps.exif_transpose(picture)  # phones store the turn separately
        picture.thumbnail((LONGEST, LONGEST))
        if picture.mode != "RGB":
            layer = picture.convert("RGBA")
            picture = Image.new("RGB", layer.size, "white")
            picture.paste(layer, mask=layer.getchannel("A"))
        out = BytesIO()
        picture.save(out, "PDF", quality=85, resolution=200)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise NotAPicture from error
    return out.getvalue()

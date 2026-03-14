"""Image processing utilities for blur-fill composite backgrounds."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageFilter

# Wide enough to cover any monitor (including 32:9 super-ultrawide).
# ASPECT_FILL will crop the excess blurred sides to fit the terminal.
COMPOSITE_ASPECT_RATIO = 32 / 9
CACHE_DIR = Path("~/.config/twm/.processed_cache").expanduser()


def blur_fill_composite(
    image_path: str | Path,
    blur_radius: int = 40,
) -> str:
    """Create a blur-fill composite for terminal backgrounds.

    Rules (applied to the final display via ASPECT_FILL):
      - Image height fills the terminal top-to-bottom.
      - Image is centered horizontally.
      - Narrower than terminal → blurred sides visible.
      - Wider than terminal  → sides cropped away.

    The composite is intentionally wider than any terminal so that
    ASPECT_FILL always scales by height and crops width.
    """
    image_path = Path(image_path)
    cache_key = _cache_key(image_path, COMPOSITE_ASPECT_RATIO, blur_radius)
    cached = CACHE_DIR / f"{cache_key}.png"
    if cached.exists() and cached.stat().st_mtime >= image_path.stat().st_mtime:
        return str(cached)

    with Image.open(image_path) as src:
        src = src.convert("RGB")
        src_w, src_h = src.size

        canvas_h = src_h
        canvas_w = int(canvas_h * COMPOSITE_ASPECT_RATIO)

        # Blurred background: stretch source to fill canvas, then blur
        bg = src.resize((canvas_w, canvas_h), Image.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=blur_radius))

        # Foreground: original at full height, centered
        x_offset = (canvas_w - src_w) // 2
        if src_w <= canvas_w:
            bg.paste(src, (x_offset, 0))
        else:
            # Source wider than canvas — center-crop it
            crop_left = (src_w - canvas_w) // 2
            cropped = src.crop((crop_left, 0, crop_left + canvas_w, canvas_h))
            bg.paste(cropped, (0, 0))

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        bg.save(cached, "PNG")

    return str(cached)


def _cache_key(image_path: Path, aspect_ratio: float, blur_radius: int) -> str:
    raw = f"{image_path}|{image_path.stat().st_size}|{aspect_ratio:.4f}|{blur_radius}"
    return hashlib.md5(raw.encode()).hexdigest()

from __future__ import annotations

from pathlib import Path
from typing import Iterable


SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def scan_images(
    directories: Iterable[Path],
    recursive: bool = True,
    extensions: set[str] | None = None,
) -> list[Path]:
    """Scan image files from one or more directories."""

    active_extensions = {
        item.lower() for item in (extensions or SUPPORTED_EXTENSIONS)
    }
    discovered: list[Path] = []

    for directory in directories:
        if not directory.exists() or not directory.is_dir():
            continue

        iterator = directory.rglob("*") if recursive else directory.glob("*")
        for candidate in iterator:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() in active_extensions:
                discovered.append(candidate.resolve())

    return sorted(set(discovered))

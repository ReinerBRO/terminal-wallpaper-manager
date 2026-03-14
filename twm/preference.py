from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from twm.models import AppConfig, TerminalType


class PreferenceError(RuntimeError):
    """Raised when a preference operation fails."""


def _blocklist_path(state_dir: Path) -> Path:
    return state_dir / "blocklist.json"


def favorites_dir(state_dir: Path) -> Path:
    return state_dir / "favorites"


def load_blocklist(state_dir: Path) -> set[str]:
    """Load the set of blocked image paths."""
    path = _blocklist_path(state_dir)
    if not path.exists():
        return set()
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, ValueError, OSError):
        return set()
    if not isinstance(data, list):
        return set()
    return {str(item) for item in data}


def save_blocklist(state_dir: Path, blocklist: set[str]) -> None:
    """Persist the blocklist to disk."""
    path = _blocklist_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(sorted(blocklist), handle, indent=2, ensure_ascii=False)


_TERM_PROGRAM_MAP: dict[str, str] = {
    "Apple_Terminal": TerminalType.TERMINAL.value,
    "iTerm.app": TerminalType.ITERM2.value,
    "ghostty": TerminalType.GHOSTTY.value,
}


def _detect_terminal() -> str | None:
    """Auto-detect the current terminal from TERM_PROGRAM env var."""
    term_program = os.environ.get("TERM_PROGRAM", "")
    return _TERM_PROGRAM_MAP.get(term_program)


def current_image(config: AppConfig, terminal_name: str | None) -> str:
    """Resolve the most recent image for a terminal (or auto-detect)."""
    history_dir = config.state_dir / "history"

    name = terminal_name or _detect_terminal()
    if name:
        return _read_latest(history_dir / f"{name}.json")

    # Fallback: find the most recent across all state files.
    best: str | None = None
    best_mtime: float = 0.0
    if history_dir.is_dir():
        for state_file in history_dir.glob("*.json"):
            try:
                latest = _read_latest(state_file)
                mtime = state_file.stat().st_mtime
                if mtime > best_mtime:
                    best = latest
                    best_mtime = mtime
            except PreferenceError:
                continue

    if best is None:
        raise PreferenceError("No current image found in history.")
    return best


def like_image(config: AppConfig, image_path: str) -> Path | None:
    """Copy the image into the favorites folder. Returns destination, or None if already exists."""
    src = Path(image_path)
    if not src.is_file():
        raise PreferenceError(f"Image not found: {src}")

    dest_dir = favorites_dir(config.state_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name

    if dest.exists():
        return None

    shutil.copy2(str(src), str(dest))
    return dest


def dislike_image(config: AppConfig, image_path: str) -> None:
    """Add the image to the blocklist."""
    blocklist = load_blocklist(config.state_dir)
    resolved = str(Path(image_path).resolve())
    blocklist.add(resolved)
    save_blocklist(config.state_dir, blocklist)


def _read_latest(state_file: Path) -> str:
    if not state_file.exists():
        raise PreferenceError(f"No history file: {state_file}")
    try:
        with state_file.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        raise PreferenceError(f"Corrupt history file: {state_file}") from exc
    recent = payload.get("recent", [])
    if not recent:
        raise PreferenceError(f"History is empty: {state_file}")
    return str(Path(recent[-1]).expanduser().resolve())

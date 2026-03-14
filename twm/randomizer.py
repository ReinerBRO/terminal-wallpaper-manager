from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from twm.models import RandomStrategy, TerminalConfig
from twm.preference import load_blocklist
from twm.utils.image_scanner import scan_images


class RandomizerError(RuntimeError):
    """Raised when no image can be selected."""


@dataclass(frozen=True)
class RandomizerState:
    cursor: int = 0
    recent: tuple[str, ...] = ()


class ImagePool:
    """A scan-once pool that can select images with multiple strategies."""

    def __init__(
        self,
        images: list[Path],
        *,
        state_file: Path | None = None,
        history_size: int = 50,
        weights: dict[str, float] | None = None,
        blocklist: set[str] | None = None,
    ) -> None:
        all_images = sorted(set(image.resolve() for image in images))
        blocked = blocklist or set()
        self.images = [img for img in all_images if str(img) not in blocked]
        self.state_file = state_file
        self.history_size = history_size
        self.weights = weights or {}

    @classmethod
    def from_terminal_config(
        cls,
        config: TerminalConfig,
        *,
        state_dir: Path,
        history_size: int,
    ) -> ImagePool:
        state_dir.mkdir(parents=True, exist_ok=True)
        images = scan_images(config.resolved_image_dirs(), recursive=config.recursive)
        state_file = state_dir / f"{config.terminal.value}.json"
        blocklist = load_blocklist(state_dir.parent)
        return cls(
            images,
            state_file=state_file,
            history_size=history_size,
            weights=config.resolved_weights(),
            blocklist=blocklist,
        )

    def select(self, strategy: RandomStrategy) -> Path:
        if not self.images:
            raise RandomizerError("No images found in the configured pool.")

        state = self._load_state()

        if strategy == RandomStrategy.RANDOM:
            selected = random.choice(self.images)
        elif strategy == RandomStrategy.NO_REPEAT:
            selected = self._select_no_repeat(state)
        elif strategy == RandomStrategy.SEQUENTIAL:
            selected = self._select_sequential(state)
        elif strategy == RandomStrategy.WEIGHTED:
            selected = self._select_weighted(state)
        else:
            raise RandomizerError(f"Unsupported random strategy: {strategy}")

        self._save_state(selected, state, strategy)
        return selected

    def as_list(self) -> list[Path]:
        return list(self.images)

    def _select_no_repeat(self, state: RandomizerState) -> Path:
        recent_set = set(state.recent)
        candidates = [image for image in self.images if str(image) not in recent_set]
        if not candidates:
            candidates = list(self.images)
        return random.choice(candidates)

    def _select_sequential(self, state: RandomizerState) -> Path:
        index = state.cursor % len(self.images)
        return self.images[index]

    def _select_weighted(self, state: RandomizerState) -> Path:
        candidates = list(self.images)
        last = state.recent[-1] if state.recent else None
        if last and len(candidates) > 1:
            filtered = [image for image in candidates if str(image) != last]
            if filtered:
                candidates = filtered

        weights = [self.weights.get(str(image), 1.0) for image in candidates]
        return random.choices(candidates, weights=weights, k=1)[0]

    def _load_state(self) -> RandomizerState:
        if self.state_file is None or not self.state_file.exists():
            return RandomizerState()

        with self.state_file.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        recent = payload.get("recent", [])
        return RandomizerState(
            cursor=int(payload.get("cursor", 0)),
            recent=tuple(str(item) for item in recent),
        )

    def _save_state(
        self,
        selected: Path,
        state: RandomizerState,
        strategy: RandomStrategy,
    ) -> None:
        if self.state_file is None:
            return

        selected_text = str(selected)
        recent = list(state.recent)
        recent.append(selected_text)
        trimmed_recent = tuple(recent[-self.history_size :])
        cursor = state.cursor + 1 if strategy == RandomStrategy.SEQUENTIAL else state.cursor
        payload = {"cursor": cursor, "recent": list(trimmed_recent)}

        with self.state_file.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)

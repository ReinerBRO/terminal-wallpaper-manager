from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path


class FitMode(str, Enum):
    CONTAIN = "contain"
    COVER = "cover"
    FILL = "fill"
    TILE = "tile"
    CENTER = "center"
    BLUR_FILL = "blur_fill"


class RandomStrategy(str, Enum):
    RANDOM = "random"
    NO_REPEAT = "no_repeat"
    SEQUENTIAL = "sequential"
    WEIGHTED = "weighted"


class TerminalType(str, Enum):
    TERMINAL = "terminal"
    ITERM2 = "iterm2"
    GHOSTTY = "ghostty"


@dataclass(frozen=True)
class BackgroundSettings:
    image_path: str | None
    opacity: float | None = None
    fit: FitMode = FitMode.CONTAIN
    blur: float | None = None
    alignment: str = "center"
    repeat: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class SchedulerSettings:
    enabled: bool = False
    default_interval_seconds: int = 1800
    startup_delay_seconds: int = 0


@dataclass(frozen=True)
class TerminalConfig:
    terminal: TerminalType
    enabled: bool = True
    images: tuple[str, ...] = ()
    recursive: bool = True
    strategy: RandomStrategy = RandomStrategy.NO_REPEAT
    interval_seconds: int | None = None
    profile: str | None = None
    profile_guid: str | None = None
    config_path: str | None = None
    weights: tuple[tuple[str, float], ...] = ()
    background: BackgroundSettings = field(
        default_factory=lambda: BackgroundSettings(image_path=None)
    )

    def resolved_image_dirs(self) -> tuple[Path, ...]:
        return tuple(Path(item).expanduser() for item in self.images)

    def resolved_weights(self) -> dict[str, float]:
        return {
            str(Path(image).expanduser()): weight for image, weight in self.weights
        }

    def effective_interval(self, scheduler: SchedulerSettings) -> int:
        return self.interval_seconds or scheduler.default_interval_seconds

    def build_settings(self, image_path: str | Path | None) -> BackgroundSettings:
        resolved_image = None if image_path is None else str(Path(image_path).expanduser())
        return replace(self.background, image_path=resolved_image)


@dataclass(frozen=True)
class AppConfig:
    source_path: Path | None
    state_dir: Path
    history_size: int = 50
    log_level: str = "INFO"
    scheduler: SchedulerSettings = field(default_factory=SchedulerSettings)
    terminals: tuple[TerminalConfig, ...] = ()

    def enabled_terminals(self) -> tuple[TerminalConfig, ...]:
        return tuple(item for item in self.terminals if item.enabled)

    def get_terminal(self, terminal: TerminalType) -> TerminalConfig | None:
        for item in self.terminals:
            if item.terminal == terminal:
                return item
        return None


CapabilityMatrix = dict[TerminalType, dict[str, bool]]


CAPABILITY_MATRIX: CapabilityMatrix = {
    TerminalType.TERMINAL: {
        "image_path": True,
        "opacity": False,
        "fit": False,
        "blur": False,
        "alignment": False,
        "repeat": False,
        "reload": True,
    },
    TerminalType.ITERM2: {
        "image_path": True,
        "opacity": True,
        "fit": True,
        "blur": False,
        "alignment": False,
        "repeat": False,
        "reload": True,
    },
    TerminalType.GHOSTTY: {
        "image_path": True,
        "opacity": True,
        "fit": True,
        "blur": False,
        "alignment": True,
        "repeat": True,
        "reload": False,
    },
}

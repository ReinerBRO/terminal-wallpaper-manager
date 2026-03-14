from __future__ import annotations

import logging
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Sequence

from twm.models import BackgroundSettings


class BackendError(RuntimeError):
    """Raised when a backend cannot complete its action."""


class TerminalBackend(ABC):
    """Common interface for all terminal backends."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.logger = logging.getLogger(f"twm.backends.{self.__class__.__name__}")

    @abstractmethod
    def name(self) -> str:
        """Human-friendly backend name."""

    @abstractmethod
    def is_installed(self) -> bool:
        """Return True when the target terminal is available."""

    @abstractmethod
    def is_running(self) -> bool:
        """Return True when the target terminal currently has a running process."""

    @abstractmethod
    def apply_background(self, settings: BackgroundSettings) -> bool:
        """Apply background settings to the target terminal."""

    @abstractmethod
    def get_capabilities(self) -> dict[str, bool]:
        """Return the capability map for the backend."""

    @abstractmethod
    def setup_new_window_hook(self) -> str:
        """Return shell hook code for new windows and tabs."""

    @abstractmethod
    def reload_if_needed(self) -> bool:
        """Reload or refresh settings when the terminal supports it."""

    def _run_command(
        self,
        command: Sequence[str],
        *,
        input_text: str | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        self.logger.debug("Running command: %s", " ".join(command))
        return subprocess.run(
            list(command),
            input=input_text,
            text=True,
            capture_output=True,
            check=check,
        )

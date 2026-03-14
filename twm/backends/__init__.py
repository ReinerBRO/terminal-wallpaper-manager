from __future__ import annotations

from twm.backends.base import TerminalBackend
from twm.backends.ghostty_backend import GhosttyBackend
from twm.backends.iterm2_backend import Iterm2Backend
from twm.backends.terminal_app import TerminalAppBackend
from twm.models import TerminalConfig, TerminalType


def create_backend(config: TerminalConfig, dry_run: bool = False) -> TerminalBackend:
    if config.terminal == TerminalType.TERMINAL:
        return TerminalAppBackend(
            profile_name=config.profile or "Basic",
            dry_run=dry_run,
        )

    if config.terminal == TerminalType.ITERM2:
        return Iterm2Backend(
            profile_name=config.profile,
            profile_guid=config.profile_guid,
            dry_run=dry_run,
        )

    if config.terminal == TerminalType.GHOSTTY:
        return GhosttyBackend(
            config_path=config.config_path,
            dry_run=dry_run,
        )

    raise ValueError(f"Unsupported terminal type: {config.terminal}")


__all__ = [
    "GhosttyBackend",
    "Iterm2Backend",
    "TerminalAppBackend",
    "TerminalBackend",
    "create_backend",
]

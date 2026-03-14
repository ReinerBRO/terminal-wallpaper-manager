from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from twm.backends import create_backend
from twm.backends.ghostty_backend import GhosttyBackend
from twm.models import AppConfig, TerminalConfig, TerminalType
from twm.randomizer import ImagePool


@dataclass(frozen=True)
class DoctorCheck:
    category: str
    target: str
    ok: bool
    message: str
    hint: str | None = None


def run_doctor(
    config: AppConfig | None = None,
    *,
    selected_terminals: Iterable[TerminalType] | None = None,
) -> list[DoctorCheck]:
    osascript_available = shutil.which("osascript") is not None
    swift_available = shutil.which("swift") is not None
    checks: list[DoctorCheck] = [
        DoctorCheck(
            category="system",
            target="osascript",
            ok=osascript_available,
            message="AppleScript runtime is available."
            if osascript_available
            else "AppleScript runtime is missing.",
            hint="Install macOS scripting support." if not osascript_available else None,
        ),
        DoctorCheck(
            category="system",
            target="swift",
            ok=swift_available,
            message="Swift toolchain is available for Terminal.app bookmarks."
            if swift_available
            else "Swift toolchain is not available.",
            hint="Install Xcode Command Line Tools for Terminal.app background bookmarks."
            if not swift_available
            else None,
        ),
    ]

    if config is not None and config.source_path is not None:
        checks.append(
            DoctorCheck(
                category="config",
                target="config-path",
                ok=config.source_path.exists(),
                message=f"Loaded config file: {config.source_path}"
                if config.source_path.exists()
                else f"Configured config file is missing: {config.source_path}",
                hint=None,
            )
        )

    terminal_configs = _resolve_terminal_configs(config, selected_terminals)
    for terminal_config in terminal_configs:
        backend = create_backend(terminal_config, dry_run=True)
        checks.extend(_check_backend(terminal_config, backend))
        checks.extend(_check_images(config, terminal_config))

    return checks


def _resolve_terminal_configs(
    config: AppConfig | None,
    selected_terminals: Iterable[TerminalType] | None,
) -> tuple[TerminalConfig, ...]:
    if config is None:
        return ()

    if selected_terminals:
        items = []
        for terminal in selected_terminals:
            terminal_config = config.get_terminal(terminal)
            if terminal_config is not None:
                items.append(terminal_config)
        return tuple(items)

    return config.terminals


def _check_backend(
    terminal_config: TerminalConfig,
    backend,
) -> list[DoctorCheck]:
    checks = [
        DoctorCheck(
            category="backend",
            target=terminal_config.terminal.value,
            ok=backend.is_installed(),
            message=f"{backend.name()} is installed."
            if backend.is_installed()
            else f"{backend.name()} is not installed.",
            hint="Install the terminal before applying backgrounds."
            if not backend.is_installed()
            else None,
        ),
        DoctorCheck(
            category="backend",
            target=f"{terminal_config.terminal.value}:running",
            ok=True,
            message=f"{backend.name()} is running."
            if backend.is_running()
            else f"{backend.name()} is not running. This is not fatal for static config updates.",
            hint=None,
        ),
    ]

    if isinstance(backend, GhosttyBackend):
        config_path = backend.config_file
        checks.append(
            DoctorCheck(
                category="backend",
                target="ghostty-config",
                ok=config_path.exists(),
                message=f"Ghostty config file exists: {config_path}"
                if config_path.exists()
                else f"Ghostty config file will be created at: {config_path}",
                hint="Create the config file manually if you want finer control before twm writes its managed block."
                if not config_path.exists()
                else None,
            )
        )

    return checks


def _check_images(
    config: AppConfig | None,
    terminal_config: TerminalConfig,
) -> list[DoctorCheck]:
    if config is None:
        return []

    if not terminal_config.images:
        return [
            DoctorCheck(
                category="images",
                target=terminal_config.terminal.value,
                ok=True,
                message="No image directories configured. One-off set commands can still work.",
                hint="Add terminals.<name>.images to enable random and daemon rotation.",
            )
        ]

    pool = ImagePool.from_terminal_config(
        terminal_config,
        state_dir=config.state_dir / "doctor",
        history_size=max(config.history_size, 1),
    )
    return [
        DoctorCheck(
            category="images",
            target=terminal_config.terminal.value,
            ok=bool(pool.as_list()),
            message=f"Discovered {len(pool.as_list())} image(s) for {terminal_config.terminal.value}."
            if pool.as_list()
            else f"No valid images found for {terminal_config.terminal.value}.",
            hint="Check image directories and file extensions."
            if not pool.as_list()
            else None,
        )
    ]

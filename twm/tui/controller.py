from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from twm.backends import create_backend
from twm.config import load_config, resolve_output_config_path, save_config
from twm.doctor import DoctorCheck, run_doctor
from twm.models import (
    AppConfig,
    BackgroundSettings,
    FitMode,
    RandomStrategy,
    SchedulerSettings,
    TerminalConfig,
    TerminalType,
)
from twm.preference import favorites_dir, load_blocklist
from twm.randomizer import ImagePool
from twm.scheduler import RotationJob, WallpaperDaemon
from twm.utils.image_scanner import scan_images
from twm.utils.logger import setup_logging


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LAUNCH_AGENT_LABEL = "com.twm.daemon"
LAUNCH_AGENT_TEMPLATE = PROJECT_ROOT / "launchd" / f"{LAUNCH_AGENT_LABEL}.plist"
LAUNCH_AGENT_PATH = Path("~/Library/LaunchAgents/com.twm.daemon.plist").expanduser()

TERMINAL_LABELS = {
    TerminalType.TERMINAL: "Terminal.app",
    TerminalType.ITERM2: "iTerm2",
    TerminalType.GHOSTTY: "Ghostty",
}
TERMINAL_ORDER = tuple(TerminalType)
TERMINAL_INDEX = {terminal: index for index, terminal in enumerate(TERMINAL_ORDER)}


@dataclass(frozen=True)
class TerminalStatus:
    terminal: TerminalType
    name: str
    installed: bool
    running: bool
    enabled: bool
    current_image: str | None
    image_count: int
    interval_seconds: int


@dataclass(frozen=True)
class GalleryEntry:
    path: Path
    width: int
    height: int
    format_name: str
    terminals: tuple[TerminalType, ...]


class TuiController:
    """Central bridge between the Textual TUI and the backend logic.

    All public methods that perform I/O are blocking and should be called
    from a Textual worker thread (``@work(thread=True)``).
    """

    def __init__(self, config_path: str | Path | None = None, *, setup_log: bool = True) -> None:
        self._config_path = resolve_output_config_path(config_path)
        self._config = self._normalize_config(
            load_config(config_path, require_exists=False)
        )
        self._setup_log = setup_log
        if setup_log:
            setup_logging(self._config.log_level)

    # -- Properties --

    @property
    def config(self) -> AppConfig:
        return self._config

    @property
    def config_path(self) -> Path:
        return self._config_path

    # -- Config access --

    def terminal_configs(self) -> tuple[TerminalConfig, ...]:
        return self._config.terminals

    def terminal_config(self, terminal: TerminalType) -> TerminalConfig:
        config = self._config.get_terminal(terminal)
        if config is None:
            raise KeyError(f"Missing terminal config: {terminal.value}")
        return config

    def scheduler_settings(self) -> SchedulerSettings:
        return self._config.scheduler

    # -- Config mutations (synchronous, fast) --

    def replace_terminal_config(self, terminal: TerminalType, new_config: TerminalConfig) -> None:
        terminals = [
            new_config if item.terminal == terminal else item
            for item in self._config.terminals
        ]
        self._persist_config(replace(self._config, terminals=tuple(terminals)))

    def replace_app_config(self, config: AppConfig) -> None:
        self._persist_config(config)

    def replace_scheduler_settings(self, scheduler: SchedulerSettings) -> None:
        self._persist_config(replace(self._config, scheduler=scheduler))

    def reload_config(self) -> None:
        self._config = self._normalize_config(
            load_config(self._config_path, require_exists=False)
        )
        if self._setup_log:
            setup_logging(self._config.log_level)

    # -- Blocking operations (call from worker threads) --

    def current_image_for_terminal(self, terminal: TerminalType) -> str | None:
        state_file = self._config.state_dir / "history" / f"{terminal.value}.json"
        if state_file.exists():
            try:
                payload = json.loads(state_file.read_text(encoding="utf-8"))
                recent = payload.get("recent", [])
                if recent:
                    return str(recent[-1])
            except (OSError, ValueError, TypeError):
                pass
        terminal_config = self.terminal_config(terminal)
        image_path = terminal_config.background.image_path
        return image_path if image_path else None

    def build_dashboard_payload(self) -> dict[str, Any]:
        statuses = [self._build_terminal_status(t) for t in TERMINAL_ORDER]
        checks = run_doctor(self._config, selected_terminals=TERMINAL_ORDER)
        warning_count = sum(1 for c in checks if not c.ok)
        return {"statuses": statuses, "checks": checks, "warning_count": warning_count}

    def scan_gallery_entries(self, terminal: TerminalType | None) -> list[GalleryEntry]:
        selected = (
            (self.terminal_config(terminal),)
            if terminal is not None
            else self.terminal_configs()
        )
        image_map: dict[Path, set[TerminalType]] = defaultdict(set)
        for tc in selected:
            for image in scan_images(tc.resolved_image_dirs(), recursive=tc.recursive):
                image_map[image].add(tc.terminal)

        entries: list[GalleryEntry] = []
        for image_path, terminals in sorted(image_map.items()):
            w, h, fmt = 0, 0, image_path.suffix.lstrip(".").upper() or "UNKNOWN"
            try:
                from PIL import Image
                with Image.open(image_path) as img:
                    w, h = img.size
                    fmt = (img.format or fmt).upper()
            except Exception:
                pass
            entries.append(GalleryEntry(
                path=image_path, width=w, height=h, format_name=fmt,
                terminals=tuple(sorted(terminals, key=lambda t: TERMINAL_INDEX[t])),
            ))
        return entries

    def apply_current_background(
        self, terminal: TerminalType, session_id: str | None = None,
    ) -> str:
        tc = self.terminal_config(terminal)
        current = self.current_image_for_terminal(terminal)
        fallback = self._fallback_image(tc)
        image_path = current or fallback
        if image_path is None:
            raise RuntimeError(f"{TERMINAL_LABELS[terminal]} 没有可用图片。")
        backend = create_backend(tc)
        settings = tc.build_settings(image_path)
        if terminal == TerminalType.ITERM2 and session_id is not None:
            backend.apply_background(settings, session_id=session_id)
        else:
            backend.apply_background(settings)
        backend.reload_if_needed()
        self._update_background_in_config(terminal, image_path)
        return image_path

    def randomize_background(
        self, terminal: TerminalType, session_id: str | None = None,
        pool_source: str = "config",
    ) -> str:
        tc = self.terminal_config(terminal)
        images = self._collect_images(tc, pool_source)
        blocklist = load_blocklist(self._config.state_dir)
        pool = ImagePool(
            images,
            state_file=self._config.state_dir / "history" / f"{terminal.value}.json",
            history_size=self._config.history_size,
            weights=tc.resolved_weights(),
            blocklist=blocklist,
        )
        image = pool.select(tc.strategy)
        backend = create_backend(tc)
        settings = tc.build_settings(image)
        if terminal == TerminalType.ITERM2 and session_id is not None:
            backend.apply_background(settings, session_id=session_id)
        else:
            backend.apply_background(settings)
        backend.reload_if_needed()
        self._update_background_in_config(terminal, str(image))
        return str(image)

    def import_images(self, terminal: TerminalType, source_paths: list[Path]) -> tuple[int, str]:
        tc = self.terminal_config(terminal)
        dirs = tc.resolved_image_dirs()
        if not dirs:
            raise RuntimeError(f"{TERMINAL_LABELS[terminal]} 尚未配置图片目录。")
        target_dir = dirs[0]
        target_dir.mkdir(parents=True, exist_ok=True)
        imported = 0
        for source in source_paths:
            if not source.is_file():
                continue
            dest = self._unique_destination(target_dir, source.name)
            shutil.copy2(source, dest)
            imported += 1
        return imported, str(target_dir)

    def enumerate_iterm2_sessions(self) -> list:
        from twm.backends.iterm2_backend import Iterm2Backend
        tc = self.terminal_config(TerminalType.ITERM2)
        backend = Iterm2Backend(profile_name=tc.profile, profile_guid=tc.profile_guid)
        return backend.enumerate_sessions()

    # -- Daemon --

    def build_daemon(self) -> WallpaperDaemon:
        jobs: list[RotationJob] = []
        active = [t for t in self.terminal_configs() if t.enabled and t.background.enabled]
        if not active:
            raise RuntimeError("没有可用于轮换的已启用终端。")
        for tc in active:
            jobs.append(RotationJob(
                name=tc.terminal.value,
                interval_seconds=tc.effective_interval(self._config.scheduler),
                callback=self._make_rotation_callback(tc),
                initial_delay_seconds=self._config.scheduler.startup_delay_seconds,
            ))
        return WallpaperDaemon(jobs)

    def daemon_status_text(self) -> str:
        return "未运行"

    def launchd_status_text(self) -> str:
        if not LAUNCH_AGENT_PATH.exists():
            return "未安装"
        result = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{LAUNCH_AGENT_LABEL}"],
            capture_output=True, text=True, check=False,
        )
        return "已安装并已加载" if result.returncode == 0 else "已安装，未加载"

    def install_launchd_agent(self) -> Path:
        payload = self._build_launchd_payload()
        LAUNCH_AGENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LAUNCH_AGENT_PATH.open("wb") as f:
            plistlib.dump(payload, f, sort_keys=False)
        subprocess.run(
            ["launchctl", "bootout", f"gui/{os.getuid()}", str(LAUNCH_AGENT_PATH)],
            capture_output=True, text=True, check=False,
        )
        result = subprocess.run(
            ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(LAUNCH_AGENT_PATH)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "launchd 安装失败。")
        return LAUNCH_AGENT_PATH

    def uninstall_launchd_agent(self) -> None:
        if LAUNCH_AGENT_PATH.exists():
            subprocess.run(
                ["launchctl", "bootout", f"gui/{os.getuid()}", str(LAUNCH_AGENT_PATH)],
                capture_output=True, text=True, check=False,
            )
            LAUNCH_AGENT_PATH.unlink(missing_ok=True)

    # -- Internal helpers --

    def _collect_images(self, tc: TerminalConfig, pool_source: str) -> list[Path]:
        images: list[Path] = []
        if pool_source in ("config", "all"):
            images.extend(scan_images(tc.resolved_image_dirs(), recursive=tc.recursive))
        if pool_source in ("favorites", "all"):
            fav_dir = favorites_dir(self._config.state_dir)
            if fav_dir.is_dir():
                images.extend(scan_images((fav_dir,), recursive=False))
        return images

    def _persist_config(self, config: AppConfig) -> None:
        destination = save_config(config, self._config_path)
        self._config_path = destination
        self._config = replace(config, source_path=destination)
        if self._setup_log:
            setup_logging(self._config.log_level)

    def _normalize_config(self, config: AppConfig) -> AppConfig:
        terminals = {item.terminal: item for item in config.terminals}
        for terminal in TerminalType:
            terminals.setdefault(terminal, self._build_default_terminal_config(terminal))
        ordered = tuple(terminals[t] for t in TERMINAL_ORDER)
        return replace(config, terminals=ordered)

    def _build_default_terminal_config(self, terminal: TerminalType) -> TerminalConfig:
        profile_name = None
        if terminal == TerminalType.TERMINAL:
            profile_name = "Basic"
        elif terminal == TerminalType.ITERM2:
            profile_name = "Default"
        return TerminalConfig(
            terminal=terminal, enabled=False,
            images=(str(Path(f"~/Pictures/Wallpapers/{terminal.value}").expanduser()),),
            recursive=True, strategy=RandomStrategy.NO_REPEAT,
            interval_seconds=1800, profile=profile_name,
            background=BackgroundSettings(
                image_path=None, opacity=1.0, fit=FitMode.CONTAIN,
                blur=0.0, alignment="center", repeat=False, enabled=True,
            ),
        )

    def _build_terminal_status(self, terminal: TerminalType) -> TerminalStatus:
        config = self.terminal_config(terminal)
        backend = create_backend(config, dry_run=True)
        image_count = len(scan_images(config.resolved_image_dirs(), recursive=config.recursive))
        return TerminalStatus(
            terminal=terminal, name=TERMINAL_LABELS[terminal],
            installed=backend.is_installed(), running=backend.is_running(),
            enabled=config.enabled,
            current_image=self.current_image_for_terminal(terminal),
            image_count=image_count,
            interval_seconds=config.effective_interval(self._config.scheduler),
        )

    def _fallback_image(self, config: TerminalConfig) -> str | None:
        images = scan_images(config.resolved_image_dirs(), recursive=config.recursive)
        return str(images[0]) if images else None

    def _update_background_in_config(self, terminal: TerminalType, image_path: str) -> None:
        config = self.terminal_config(terminal)
        updated_bg = replace(config.background, image_path=image_path)
        self.replace_terminal_config(terminal, replace(config, background=updated_bg))

    def _unique_destination(self, target_dir: Path, name: str) -> Path:
        candidate = target_dir / name
        if not candidate.exists():
            return candidate
        stem, suffix = Path(name).stem, Path(name).suffix
        index = 1
        while True:
            candidate = target_dir / f"{stem}-{index}{suffix}"
            if not candidate.exists():
                return candidate
            index += 1

    def _make_rotation_callback(self, tc: TerminalConfig):
        def callback() -> None:
            pool = ImagePool.from_terminal_config(
                tc, state_dir=self._config.state_dir / "history",
                history_size=self._config.history_size,
            )
            image = pool.select(tc.strategy)
            backend = create_backend(tc)
            backend.apply_background(tc.build_settings(image))
            backend.reload_if_needed()
        return callback

    def _build_launchd_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": [],
            "RunAtLoad": True, "KeepAlive": True,
            "WorkingDirectory": str(Path.home()),
            "StandardOutPath": str(self._config.state_dir / "daemon.out.log"),
            "StandardErrorPath": str(self._config.state_dir / "daemon.err.log"),
            "EnvironmentVariables": {
                "PATH": os.environ.get("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"),
            },
        }
        if LAUNCH_AGENT_TEMPLATE.exists():
            with LAUNCH_AGENT_TEMPLATE.open("rb") as f:
                payload = plistlib.load(f)
        payload["ProgramArguments"] = self._resolve_launchd_command()
        payload["WorkingDirectory"] = str(Path.home())
        payload["StandardOutPath"] = str(self._config.state_dir / "daemon.out.log")
        payload["StandardErrorPath"] = str(self._config.state_dir / "daemon.err.log")
        env = payload.get("EnvironmentVariables", {})
        env["PATH"] = os.environ.get("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")
        payload["EnvironmentVariables"] = env
        return payload

    def _resolve_launchd_command(self) -> list[str]:
        twm_cmd = shutil.which("twm")
        if twm_cmd:
            return [twm_cmd, "--config", str(self._config_path), "daemon"]
        exe = Path(sys.executable)
        if exe.name.startswith("python"):
            return [str(exe), "-m", "twm.cli", "--config", str(self._config_path), "daemon"]
        raise RuntimeError("未找到 twm CLI。")


def summarize_checks(checks: list[DoctorCheck]) -> str:
    warnings = [c for c in checks if not c.ok]
    if not warnings:
        return "Doctor 检查全部通过。"
    preview = "；".join(f"{c.target}: {c.message}" for c in warnings[:3])
    if len(warnings) > 3:
        preview += "；…"
    return f"{len(warnings)} 项告警。{preview}"

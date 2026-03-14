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

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImageReader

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
from twm.randomizer import ImagePool
from twm.scheduler import RotationJob, WallpaperDaemon
from twm.utils.image_scanner import scan_images
from twm.utils.logger import setup_logging

from .workers import DaemonThread, TaskThread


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


class GuiController(QObject):
    """Central bridge between the Qt views and the existing backend logic."""

    config_changed = Signal()
    busy_changed = Signal(bool, str)
    status_message = Signal(str)
    error_raised = Signal(str)
    dashboard_ready = Signal(object)
    gallery_ready = Signal(object)
    iterm2_sessions_ready = Signal(object)
    daemon_state_changed = Signal(bool, str)
    launchd_state_changed = Signal(str)

    def __init__(self, config_path: str | Path | None = None) -> None:
        super().__init__()
        self._config_path = resolve_output_config_path(config_path)
        self._config = self._normalize_config(
            load_config(config_path, require_exists=False)
        )
        setup_logging(self._config.log_level)

        self._threads: set[TaskThread] = set()
        self._active_task_count = 0
        self._daemon_thread: DaemonThread | None = None

    @property
    def config(self) -> AppConfig:
        return self._config

    @property
    def config_path(self) -> Path:
        return self._config_path

    def terminal_configs(self) -> tuple[TerminalConfig, ...]:
        return self._config.terminals

    def terminal_config(self, terminal: TerminalType) -> TerminalConfig:
        config = self._config.get_terminal(terminal)
        if config is None:
            raise KeyError(f"Missing terminal config: {terminal.value}")
        return config

    def scheduler_settings(self) -> SchedulerSettings:
        return self._config.scheduler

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
        setup_logging(self._config.log_level)
        self.config_changed.emit()
        self.status_message.emit(f"已从 {self._config_path} 重新加载配置。")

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
        if image_path:
            return image_path

        return None

    def request_dashboard_refresh(self) -> None:
        self._run_task(
            "正在刷新概览…",
            self._build_dashboard_payload,
            self.dashboard_ready.emit,
        )

    def request_gallery_refresh(self, terminal: TerminalType | None = None) -> None:
        self._run_task(
            "正在扫描图片库…",
            lambda: self._scan_gallery_entries(terminal),
            self.gallery_ready.emit,
        )

    def request_iterm2_sessions(self) -> None:
        from twm.backends.iterm2_backend import Iterm2Backend

        def task():
            config = self.terminal_config(TerminalType.ITERM2)
            backend = Iterm2Backend(
                profile_name=config.profile,
                profile_guid=config.profile_guid,
            )
            return backend.enumerate_sessions()

        self._run_task(
            "正在获取 iTerm2 会话列表…",
            task,
            self.iterm2_sessions_ready.emit,
        )

    def apply_current_background(self, terminal: TerminalType, session_id: str | None = None) -> None:
        terminal_config = self.terminal_config(terminal)
        current_image = self.current_image_for_terminal(terminal)
        fallback_image = self._fallback_image_for_terminal(terminal_config)
        image_path = current_image or fallback_image

        if image_path is None:
            self.error_raised.emit(
                f"{TERMINAL_LABELS[terminal]} 没有可用图片。请先配置图片目录。"
            )
            return

        def task() -> str:
            backend = create_backend(terminal_config)
            settings = terminal_config.build_settings(image_path)
            if terminal == TerminalType.ITERM2 and session_id is not None:
                backend.apply_background(settings, session_id=session_id)
            else:
                backend.apply_background(settings)
            backend.reload_if_needed()
            return image_path

        self._run_task(
            f"正在应用 {TERMINAL_LABELS[terminal]} 背景…",
            task,
            lambda applied_path: self._handle_image_applied(terminal, applied_path),
        )

    def randomize_background(self, terminal: TerminalType, session_id: str | None = None) -> None:
        terminal_config = self.terminal_config(terminal)

        def task() -> str:
            pool = ImagePool.from_terminal_config(
                terminal_config,
                state_dir=self._config.state_dir / "history",
                history_size=self._config.history_size,
            )
            image = pool.select(terminal_config.strategy)
            backend = create_backend(terminal_config)
            settings = terminal_config.build_settings(image)
            if terminal == TerminalType.ITERM2 and session_id is not None:
                backend.apply_background(settings, session_id=session_id)
            else:
                backend.apply_background(settings)
            backend.reload_if_needed()
            return str(image)

        self._run_task(
            f"正在随机切换 {TERMINAL_LABELS[terminal]} 背景…",
            task,
            lambda applied_path: self._handle_image_applied(terminal, applied_path),
        )

    def import_images(self, terminal: TerminalType, source_paths: list[Path]) -> None:
        target_dir = self._first_image_directory(self.terminal_config(terminal))
        if target_dir is None:
            self.error_raised.emit(
                f"{TERMINAL_LABELS[terminal]} 尚未配置图片目录，无法导入。"
            )
            return

        def task() -> tuple[int, str]:
            target_dir.mkdir(parents=True, exist_ok=True)
            imported = 0
            for source in source_paths:
                if not source.is_file():
                    continue
                destination = self._unique_destination(target_dir, source.name)
                shutil.copy2(source, destination)
                imported += 1
            return imported, str(target_dir)

        self._run_task(
            f"正在导入图片到 {TERMINAL_LABELS[terminal]} 图片库…",
            task,
            lambda result: self._handle_images_imported(result),
        )

    def start_daemon(self) -> None:
        if self._daemon_thread is not None and self._daemon_thread.isRunning():
            self.status_message.emit("轮换 daemon 已经在运行。")
            return

        self._daemon_thread = DaemonThread(self._build_daemon)
        self._daemon_thread.state_changed.connect(self.daemon_state_changed.emit)
        self._daemon_thread.error_raised.connect(self.error_raised.emit)
        self._daemon_thread.finished.connect(self._clear_daemon_thread)
        self._daemon_thread.start()

    def stop_daemon(self) -> None:
        if self._daemon_thread is None:
            self.status_message.emit("轮换 daemon 当前未运行。")
            return

        self._daemon_thread.stop()
        self.status_message.emit("正在停止轮换 daemon…")

    def daemon_status_text(self) -> str:
        if self._daemon_thread is not None and self._daemon_thread.isRunning():
            return "运行中"
        return "未运行"

    def launchd_status_text(self) -> str:
        if not LAUNCH_AGENT_PATH.exists():
            return "未安装"

        completed = subprocess.run(
            [
                "launchctl",
                "print",
                f"gui/{os.getuid()}/{LAUNCH_AGENT_LABEL}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode == 0:
            return "已安装并已加载"
        return "已安装，未加载"

    def install_launchd_agent(self) -> None:
        self._run_task(
            "正在安装 launchd 任务…",
            self._install_launchd_agent_sync,
            lambda _: self.launchd_state_changed.emit(self.launchd_status_text()),
        )

    def uninstall_launchd_agent(self) -> None:
        self._run_task(
            "正在卸载 launchd 任务…",
            self._uninstall_launchd_agent_sync,
            lambda _: self.launchd_state_changed.emit(self.launchd_status_text()),
        )

    def _persist_config(self, config: AppConfig) -> None:
        destination = save_config(config, self._config_path)
        self._config_path = destination
        self._config = replace(config, source_path=destination)
        setup_logging(self._config.log_level)
        self.config_changed.emit()
        self.status_message.emit(f"配置已自动保存到 {destination}。")

    def _normalize_config(self, config: AppConfig) -> AppConfig:
        terminals = {item.terminal: item for item in config.terminals}
        for terminal in TerminalType:
            terminals.setdefault(terminal, self._build_default_terminal_config(terminal))

        ordered_terminals = tuple(terminals[item] for item in TERMINAL_ORDER)
        return replace(config, terminals=ordered_terminals)

    def _build_default_terminal_config(self, terminal: TerminalType) -> TerminalConfig:
        profile_name = None
        if terminal == TerminalType.TERMINAL:
            profile_name = "Basic"
        elif terminal == TerminalType.ITERM2:
            profile_name = "Default"

        return TerminalConfig(
            terminal=terminal,
            enabled=False,
            images=(str(Path(f"~/Pictures/Wallpapers/{terminal.value}").expanduser()),),
            recursive=True,
            strategy=RandomStrategy.NO_REPEAT,
            interval_seconds=1800,
            profile=profile_name,
            background=BackgroundSettings(
                image_path=None,
                opacity=1.0,
                fit=FitMode.CONTAIN,
                blur=0.0,
                alignment="center",
                repeat=False,
                enabled=True,
            ),
        )

    def _build_dashboard_payload(self) -> dict[str, Any]:
        statuses = [self._build_terminal_status(terminal) for terminal in TERMINAL_ORDER]
        checks = run_doctor(self._config, selected_terminals=TERMINAL_ORDER)
        warning_count = sum(1 for check in checks if not check.ok)
        return {
            "statuses": statuses,
            "checks": checks,
            "warning_count": warning_count,
        }

    def _build_terminal_status(self, terminal: TerminalType) -> TerminalStatus:
        config = self.terminal_config(terminal)
        backend = create_backend(config, dry_run=True)
        image_count = len(scan_images(config.resolved_image_dirs(), recursive=config.recursive))
        return TerminalStatus(
            terminal=terminal,
            name=TERMINAL_LABELS[terminal],
            installed=backend.is_installed(),
            running=backend.is_running(),
            enabled=config.enabled,
            current_image=self.current_image_for_terminal(terminal),
            image_count=image_count,
            interval_seconds=config.effective_interval(self._config.scheduler),
        )

    def _scan_gallery_entries(self, terminal: TerminalType | None) -> list[GalleryEntry]:
        selected = (
            (self.terminal_config(terminal),)
            if terminal is not None
            else self.terminal_configs()
        )
        image_map: dict[Path, set[TerminalType]] = defaultdict(set)
        for terminal_config in selected:
            for image in scan_images(
                terminal_config.resolved_image_dirs(),
                recursive=terminal_config.recursive,
            ):
                image_map[image].add(terminal_config.terminal)

        entries: list[GalleryEntry] = []
        for image_path, terminals in sorted(image_map.items()):
            reader = QImageReader(str(image_path))
            size = reader.size()
            format_bytes = bytes(reader.format())
            format_name = (
                format_bytes.decode("ascii", errors="ignore").upper()
                if format_bytes
                else image_path.suffix.lstrip(".").upper()
            )
            entries.append(
                GalleryEntry(
                    path=image_path,
                    width=max(size.width(), 0),
                    height=max(size.height(), 0),
                    format_name=format_name or "UNKNOWN",
                    terminals=tuple(
                        sorted(terminals, key=lambda item: TERMINAL_INDEX[item])
                    ),
                )
            )

        return entries

    def _run_task(
        self,
        busy_message: str,
        task,
        on_success,
    ) -> None:
        thread = TaskThread(task)
        self._threads.add(thread)
        self._active_task_count += 1
        self.busy_changed.emit(True, busy_message)

        def handle_success(result: object) -> None:
            on_success(result)

        def handle_error(message: str) -> None:
            self.error_raised.emit(message)

        def handle_finished() -> None:
            self._threads.discard(thread)
            self._active_task_count = max(self._active_task_count - 1, 0)
            if self._active_task_count == 0:
                self.busy_changed.emit(False, "")

        thread.result_ready.connect(handle_success)
        thread.error_raised.connect(handle_error)
        thread.finished.connect(handle_finished)
        thread.start()

    def _handle_image_applied(self, terminal: TerminalType, image_path: str) -> None:
        config = self.terminal_config(terminal)
        updated_background = replace(config.background, image_path=image_path)
        self.replace_terminal_config(terminal, replace(config, background=updated_background))
        self.status_message.emit(
            f"{TERMINAL_LABELS[terminal]} 已应用背景：{image_path}"
        )
        self.request_dashboard_refresh()

    def _handle_images_imported(self, result: tuple[int, str]) -> None:
        self.status_message.emit(f"已导入 {result[0]} 张图片到 {result[1]}。")
        self.request_gallery_refresh()

    def _fallback_image_for_terminal(self, config: TerminalConfig) -> str | None:
        images = scan_images(config.resolved_image_dirs(), recursive=config.recursive)
        if not images:
            return None
        return str(images[0])

    def _first_image_directory(self, config: TerminalConfig) -> Path | None:
        directories = config.resolved_image_dirs()
        if not directories:
            return None
        return directories[0]

    def _unique_destination(self, target_dir: Path, name: str) -> Path:
        candidate = target_dir / name
        if not candidate.exists():
            return candidate

        stem = Path(name).stem
        suffix = Path(name).suffix
        index = 1
        while True:
            candidate = target_dir / f"{stem}-{index}{suffix}"
            if not candidate.exists():
                return candidate
            index += 1

    def _build_daemon(self) -> WallpaperDaemon:
        jobs: list[RotationJob] = []
        active_terminals = [
            terminal for terminal in self.terminal_configs()
            if terminal.enabled and terminal.background.enabled
        ]
        if not active_terminals:
            raise RuntimeError("没有可用于轮换的已启用终端。")

        for terminal_config in active_terminals:
            jobs.append(
                RotationJob(
                    name=terminal_config.terminal.value,
                    interval_seconds=terminal_config.effective_interval(self._config.scheduler),
                    callback=self._make_rotation_callback(terminal_config),
                    initial_delay_seconds=self._config.scheduler.startup_delay_seconds,
                )
            )

        return WallpaperDaemon(jobs)

    def _make_rotation_callback(self, terminal_config: TerminalConfig):
        def callback() -> None:
            pool = ImagePool.from_terminal_config(
                terminal_config,
                state_dir=self._config.state_dir / "history",
                history_size=self._config.history_size,
            )
            image = pool.select(terminal_config.strategy)
            backend = create_backend(terminal_config)
            backend.apply_background(terminal_config.build_settings(image))
            backend.reload_if_needed()
            self.status_message.emit(
                f"{TERMINAL_LABELS[terminal_config.terminal]} 已轮换到 {image}"
            )

        return callback

    def _clear_daemon_thread(self) -> None:
        self._daemon_thread = None

    def _install_launchd_agent_sync(self) -> Path:
        payload = self._build_launchd_payload()
        LAUNCH_AGENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LAUNCH_AGENT_PATH.open("wb") as handle:
            plistlib.dump(payload, handle, sort_keys=False)

        subprocess.run(
            [
                "launchctl",
                "bootout",
                f"gui/{os.getuid()}",
                str(LAUNCH_AGENT_PATH),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        completed = subprocess.run(
            [
                "launchctl",
                "bootstrap",
                f"gui/{os.getuid()}",
                str(LAUNCH_AGENT_PATH),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr.strip() or "launchd 安装失败。")

        self.status_message.emit(f"已安装 launchd 任务到 {LAUNCH_AGENT_PATH}。")
        return LAUNCH_AGENT_PATH

    def _uninstall_launchd_agent_sync(self) -> None:
        if LAUNCH_AGENT_PATH.exists():
            subprocess.run(
                [
                    "launchctl",
                    "bootout",
                    f"gui/{os.getuid()}",
                    str(LAUNCH_AGENT_PATH),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            LAUNCH_AGENT_PATH.unlink(missing_ok=True)

        self.status_message.emit("launchd 任务已卸载。")

    def _build_launchd_payload(self) -> dict[str, Any]:
        payload = self._default_launchd_payload()
        if LAUNCH_AGENT_TEMPLATE.exists():
            with LAUNCH_AGENT_TEMPLATE.open("rb") as handle:
                payload = plistlib.load(handle)

        payload["ProgramArguments"] = self._resolve_launchd_command()
        payload["WorkingDirectory"] = str(Path.home())
        payload["StandardOutPath"] = str(self._config.state_dir / "daemon.out.log")
        payload["StandardErrorPath"] = str(self._config.state_dir / "daemon.err.log")
        environment = payload.get("EnvironmentVariables", {})
        environment["PATH"] = os.environ.get(
            "PATH",
            "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        )
        payload["EnvironmentVariables"] = environment
        return payload

    def _default_launchd_payload(self) -> dict[str, Any]:
        return {
            "Label": LAUNCH_AGENT_LABEL,
            "ProgramArguments": [],
            "RunAtLoad": True,
            "KeepAlive": True,
            "WorkingDirectory": str(Path.home()),
            "StandardOutPath": str(self._config.state_dir / "daemon.out.log"),
            "StandardErrorPath": str(self._config.state_dir / "daemon.err.log"),
            "EnvironmentVariables": {
                "PATH": os.environ.get(
                    "PATH",
                    "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                ),
            },
        }

    def _resolve_launchd_command(self) -> list[str]:
        twm_command = shutil.which("twm")
        if twm_command:
            return [twm_command, "--config", str(self._config_path), "daemon"]

        executable = Path(sys.executable)
        if executable.name.startswith("python"):
            return [
                str(executable),
                "-m",
                "twm.cli",
                "--config",
                str(self._config_path),
                "daemon",
            ]

        raise RuntimeError(
            "未找到 twm CLI。请先在当前 Python 环境中安装项目，再安装 launchd 任务。"
        )


def summarize_checks(checks: list[DoctorCheck]) -> str:
    warnings = [check for check in checks if not check.ok]
    if not warnings:
        return "Doctor 检查全部通过。"

    preview = "；".join(f"{item.target}: {item.message}" for item in warnings[:3])
    if len(warnings) > 3:
        preview += "；…"
    return f"{len(warnings)} 项告警。{preview}"

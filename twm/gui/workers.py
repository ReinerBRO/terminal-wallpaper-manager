from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QThread, Signal

from twm.scheduler import WallpaperDaemon


class TaskThread(QThread):
    """Run one callable off the GUI thread and return its result."""

    result_ready = Signal(object)
    error_raised = Signal(str)

    def __init__(self, task: Callable[[], Any]) -> None:
        super().__init__()
        self._task = task

    def run(self) -> None:
        try:
            result = self._task()
        except Exception as exc:  # pragma: no cover - Qt thread boundary
            self.error_raised.emit(str(exc))
            return

        self.result_ready.emit(result)


class DaemonThread(QThread):
    """Run the existing in-process daemon in a managed Qt thread."""

    state_changed = Signal(bool, str)
    error_raised = Signal(str)

    def __init__(self, daemon_factory: Callable[[], WallpaperDaemon]) -> None:
        super().__init__()
        self._daemon_factory = daemon_factory
        self._daemon: WallpaperDaemon | None = None

    def run(self) -> None:
        try:
            self._daemon = self._daemon_factory()
            self.state_changed.emit(
                True,
                f"运行中，共 {len(self._daemon.jobs)} 个轮换任务。",
            )
            self._daemon.start()
        except Exception as exc:  # pragma: no cover - Qt thread boundary
            self.error_raised.emit(str(exc))
        finally:
            self.state_changed.emit(False, "已停止。")

    def stop(self) -> None:
        if self._daemon is not None:
            self._daemon.stop()

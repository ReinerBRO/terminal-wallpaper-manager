from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Callable


RotationCallback = Callable[[], None]


@dataclass
class RotationJob:
    name: str
    interval_seconds: int
    callback: RotationCallback
    initial_delay_seconds: int = 0
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("RotationJob"))
    stop_event: threading.Event = field(default_factory=threading.Event)
    timer: threading.Timer | None = None

    def start(self) -> None:
        self.logger.info(
            "Starting rotation job %s with interval %ss.",
            self.name,
            self.interval_seconds,
        )
        self._schedule_next(self.initial_delay_seconds)

    def stop(self) -> None:
        self.stop_event.set()
        if self.timer is not None:
            self.timer.cancel()

    def _schedule_next(self, delay: int) -> None:
        if self.stop_event.is_set():
            return

        self.timer = threading.Timer(delay, self._run)
        self.timer.daemon = True
        self.timer.start()

    def _run(self) -> None:
        if self.stop_event.is_set():
            return

        try:
            self.callback()
        except Exception as exc:  # pragma: no cover - defensive logging
            self.logger.exception("Rotation job %s failed: %s", self.name, exc)
        finally:
            self._schedule_next(self.interval_seconds)


class WallpaperDaemon:
    """A small in-process scheduler for terminal wallpaper rotation."""

    def __init__(self, jobs: list[RotationJob]) -> None:
        self.jobs = jobs
        self.stop_event = threading.Event()
        self.logger = logging.getLogger(self.__class__.__name__)

    def start(self) -> None:
        for job in self.jobs:
            job.start()

        self.logger.info("Daemon started with %s job(s).", len(self.jobs))
        try:
            self.stop_event.wait()
        except KeyboardInterrupt:
            self.logger.info("Interrupted by user, shutting down.")
            self.stop()

    def stop(self) -> None:
        self.stop_event.set()
        for job in self.jobs:
            job.stop()

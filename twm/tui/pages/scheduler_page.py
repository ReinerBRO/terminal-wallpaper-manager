from __future__ import annotations

from dataclasses import replace

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, Static, Switch

from twm.tui.controller import TuiController


class SchedulerPane(Static):
    """Scheduler settings — Claude aesthetic."""

    def __init__(self, controller: TuiController, **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller

    def compose(self) -> ComposeResult:
        sched = self._controller.scheduler_settings()

        yield Label("定时任务", classes="page-title")
        with VerticalScroll(id="sched-scroll"):
            with Vertical(classes="field-row"):
                yield Label("启用定时轮换")
                yield Switch(value=sched.enabled, id="sched-enabled")

            with Vertical(classes="field-row"):
                yield Label("默认间隔 (秒)")
                yield Input(
                    value=str(sched.default_interval_seconds),
                    id="sched-interval",
                )

            with Vertical(classes="field-row"):
                yield Label("启动延迟 (秒)")
                yield Input(
                    value=str(sched.startup_delay_seconds),
                    id="sched-delay",
                )

            with Horizontal(classes="field-row"):
                yield Button("保存", variant="primary", id="sched-save")

            yield Label("守护进程", classes="section-title")

            with Vertical(classes="daemon-status"):
                yield Label("  加载中…", id="sched-daemon-status", classes="card-detail")
                yield Label("", id="sched-launchd-status", classes="card-detail")

            yield Label("")
            with Horizontal(classes="field-row"):
                yield Button("安装 LaunchAgent", id="sched-install")
                yield Button("卸载 LaunchAgent", variant="error", id="sched-uninstall")

    def on_mount(self) -> None:
        self._refresh_status()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "sched-save":
            self._save_settings()
        elif bid == "sched-install":
            self._install_agent()
        elif bid == "sched-uninstall":
            self._uninstall_agent()

    def _save_settings(self) -> None:
        enabled = self.query_one("#sched-enabled", Switch).value
        interval_raw = self.query_one("#sched-interval", Input).value.strip()
        delay_raw = self.query_one("#sched-delay", Input).value.strip()
        interval = int(interval_raw) if interval_raw.isdigit() else 1800
        delay = int(delay_raw) if delay_raw.isdigit() else 0

        sched = self._controller.scheduler_settings()
        new_sched = replace(
            sched,
            enabled=enabled,
            default_interval_seconds=interval,
            startup_delay_seconds=delay,
        )
        self._controller.replace_scheduler_settings(new_sched)
        self.notify("定时设置已保存")

    @work(thread=True)
    def _refresh_status(self) -> None:
        daemon_text = self._controller.daemon_status_text()
        launchd_text = self._controller.launchd_status_text()
        self.app.call_from_thread(self._update_status_labels, daemon_text, launchd_text)

    def _update_status_labels(self, daemon: str, launchd: str) -> None:
        self.query_one("#sched-daemon-status", Label).update(f"  Daemon        {daemon}")
        self.query_one("#sched-launchd-status", Label).update(f"  LaunchAgent   {launchd}")

    @work(thread=True)
    def _install_agent(self) -> None:
        try:
            path = self._controller.install_launchd_agent()
            self.app.call_from_thread(self.notify, f"已安装: {path}")
        except Exception as exc:
            self.app.call_from_thread(self.notify, f"安装失败: {exc}", severity="error")
        daemon_text = self._controller.daemon_status_text()
        launchd_text = self._controller.launchd_status_text()
        self.app.call_from_thread(self._update_status_labels, daemon_text, launchd_text)

    @work(thread=True)
    def _uninstall_agent(self) -> None:
        try:
            self._controller.uninstall_launchd_agent()
            self.app.call_from_thread(self.notify, "已卸载")
        except Exception as exc:
            self.app.call_from_thread(self.notify, f"卸载失败: {exc}", severity="error")
        daemon_text = self._controller.daemon_status_text()
        launchd_text = self._controller.launchd_status_text()
        self.app.call_from_thread(self._update_status_labels, daemon_text, launchd_text)

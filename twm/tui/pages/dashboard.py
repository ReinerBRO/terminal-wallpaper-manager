from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Label, Static
from textual import work

from twm.doctor import DoctorCheck
from twm.tui.controller import TerminalStatus, TuiController


class TerminalCard(Static):
    """Single terminal status card — warm Claude style."""

    def __init__(self, status: TerminalStatus, **kwargs) -> None:
        super().__init__(**kwargs)
        self._status = status

    def compose(self) -> ComposeResult:
        s = self._status

        # Status line
        badges: list[str] = []
        if s.installed:
            badges.append("已安装")
        else:
            badges.append("未安装")
        if s.running:
            badges.append("运行中")
        enabled_text = "已启用" if s.enabled else "已禁用"
        interval_min = s.interval_seconds // 60

        yield Label(f"  {s.name}", classes="card-title")
        yield Label(
            f"    {'  ·  '.join(badges)}  ·  轮换 {enabled_text}",
            classes="card-detail",
        )
        image_display = s.current_image or "—"
        yield Label(f"    当前  {image_display}", classes="card-detail")
        yield Label(
            f"    {s.image_count} 张图片  ·  {interval_min} 分钟间隔",
            classes="card-detail",
        )


class DoctorSummary(Static):
    """Doctor check summary — Claude aesthetic."""

    def __init__(self, checks: list[DoctorCheck], warning_count: int, **kwargs) -> None:
        super().__init__(**kwargs)
        self._checks = checks
        self._warning_count = warning_count

    def compose(self) -> ComposeResult:
        if self._warning_count == 0:
            yield Label("  ✓  环境检查全部通过", classes="doctor-ok")
        else:
            yield Label(
                f"  ⚠  {self._warning_count} 项需要注意",
                classes="doctor-warn",
            )
            for check in self._checks:
                if not check.ok:
                    yield Label(f"    ·  {check.target}: {check.message}", classes="card-detail")
                    if check.hint:
                        yield Label(f"       {check.hint}", classes="doctor-hint")


class DashboardPane(Static):
    """Overview dashboard — Claude aesthetic."""

    def __init__(self, controller: TuiController, **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller

    def compose(self) -> ComposeResult:
        yield Label("概览", classes="page-title")
        yield VerticalScroll(
            Label("  正在加载…", classes="text-muted"),
            id="dashboard-content",
        )

    def on_mount(self) -> None:
        self._load_data()

    @work(thread=True)
    def _load_data(self) -> None:
        payload = self._controller.build_dashboard_payload()
        self.app.call_from_thread(self._render_payload, payload)

    def _render_payload(self, payload: dict[str, Any]) -> None:
        container = self.query_one("#dashboard-content", VerticalScroll)
        container.remove_children()

        for status in payload["statuses"]:
            container.mount(TerminalCard(status, classes="terminal-card"))

        container.mount(
            DoctorSummary(
                payload["checks"],
                payload["warning_count"],
                classes="doctor-summary",
            )
        )

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Label, Static

from twm import __version__
from twm.tui.controller import TuiController


class AboutPane(Static):
    """About page — Claude aesthetic."""

    def __init__(self, controller: TuiController, **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller

    def compose(self) -> ComposeResult:
        cfg = self._controller.config

        yield Label("关于", classes="page-title")
        yield VerticalScroll(
            Label(""),
            Label("  Terminal Wallpaper Manager", classes="about-brand"),
            Label(f"  v{__version__}", classes="about-version"),
            Label(""),
            Label("  ─────────────────────────────────", classes="about-separator"),
            Label(""),
            Label(f"  配置文件    {cfg.source_path or '默认'}", classes="about-info"),
            Label(f"  状态目录    {cfg.state_dir}", classes="about-info"),
            Label(f"  历史容量    {cfg.history_size}", classes="about-info"),
            Label(f"  日志级别    {cfg.log_level}", classes="about-info"),
            Label(""),
            Label("  ─────────────────────────────────", classes="about-separator"),
            Label(""),
            Label("  快捷键", classes="section-title"),
            Label(""),
            Label("  q          退出", classes="about-info"),
            Label("  r          刷新配置", classes="about-info"),
            Label("  1 - 7      切换页面", classes="about-info"),
            Label(""),
            Label("  ─────────────────────────────────", classes="about-separator"),
            Label(""),
            Label("  统一管理 Terminal.app · iTerm2 · Ghostty", classes="text-muted"),
            Label("  终端背景图片", classes="text-muted"),
            id="about-content",
        )

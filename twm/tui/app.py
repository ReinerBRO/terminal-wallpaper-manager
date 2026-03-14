from __future__ import annotations

import logging

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import ContentSwitcher

from twm.tui.controller import TuiController
from twm.tui.screens.main_screen import MainScreen

log = logging.getLogger(__name__)


class TwmApp(App):
    """Terminal Wallpaper Manager TUI."""

    TITLE = "Terminal Wallpaper Manager"
    CSS_PATH = "styles/app.tcss"

    BINDINGS = [
        Binding("q", "quit", "退出", show=True),
        Binding("r", "refresh", "刷新", show=True),
        Binding("1", "nav('dashboard')", "概览", show=False),
        Binding("2", "nav('terminal')", "Terminal", show=False),
        Binding("3", "nav('iterm2')", "iTerm2", show=False),
        Binding("4", "nav('ghostty')", "Ghostty", show=False),
        Binding("5", "nav('gallery')", "图片库", show=False),
        Binding("6", "nav('scheduler')", "定时", show=False),
        Binding("7", "nav('about')", "关于", show=False),
    ]

    def __init__(self, controller: TuiController | None = None) -> None:
        super().__init__()
        self._controller = controller or TuiController()

    def compose(self) -> ComposeResult:
        yield MainScreen(self._controller)

    def action_refresh(self) -> None:
        """Reload config and re-mount the current pane."""
        self._controller.reload_config()
        self.notify("配置已刷新")

    def action_nav(self, page_id: str) -> None:
        """Switch to a page by number key."""
        try:
            self.query_one("#content", ContentSwitcher).current = page_id
        except Exception:
            log.debug("Failed to navigate to page %s", page_id, exc_info=True)


def main() -> None:
    """Entry point for ``twm-tui`` console script."""
    TwmApp().run()

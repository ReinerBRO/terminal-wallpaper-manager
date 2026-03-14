from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import ContentSwitcher, Footer, Label, ListItem, ListView, Static

from twm.models import TerminalType
from twm.tui.controller import TERMINAL_LABELS, TuiController
from twm.tui.pages.dashboard import DashboardPane
from twm.tui.pages.terminal_settings import TerminalSettingsPane
from twm.tui.pages.image_gallery import ImageGalleryPane
from twm.tui.pages.scheduler_page import SchedulerPane
from twm.tui.pages.about_page import AboutPane


NAV_ITEMS = [
    ("dashboard", "  ◈  概览"),
    ("terminal",  "  ◇  Terminal.app"),
    ("iterm2",    "  ◇  iTerm2"),
    ("ghostty",   "  ◇  Ghostty"),
    ("gallery",   "  ◈  图片库"),
    ("scheduler", "  ◈  定时任务"),
    ("about",     "  ◈  关于"),
]


class NavItem(ListItem):
    def __init__(self, page_id: str, label: str) -> None:
        super().__init__(Label(label), id=f"nav-{page_id}")
        self.page_id = page_id


class MainScreen(Static):
    """Sidebar + content switcher layout — Claude aesthetic."""

    def __init__(self, controller: TuiController) -> None:
        super().__init__()
        self._controller = controller

    def compose(self) -> ComposeResult:
        yield Label(
            "  ◉  Terminal Wallpaper Manager",
            id="app-header",
        )
        with Horizontal(id="main-layout"):
            with ListView(id="sidebar"):
                for page_id, label in NAV_ITEMS:
                    yield NavItem(page_id, label)
            with ContentSwitcher(id="content", initial="dashboard"):
                yield DashboardPane(self._controller, id="dashboard")
                yield TerminalSettingsPane(
                    TerminalType.TERMINAL, self._controller, id="terminal",
                )
                yield TerminalSettingsPane(
                    TerminalType.ITERM2, self._controller, id="iterm2",
                )
                yield TerminalSettingsPane(
                    TerminalType.GHOSTTY, self._controller, id="ghostty",
                )
                yield ImageGalleryPane(self._controller, id="gallery")
                yield SchedulerPane(self._controller, id="scheduler")
                yield AboutPane(self._controller, id="about")
        yield Label(
            "  q 退出  r 刷新  1-7 导航",
            id="app-footer",
        )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if isinstance(item, NavItem):
            self.query_one("#content", ContentSwitcher).current = item.page_id

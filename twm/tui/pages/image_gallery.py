from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, DataTable, Label, Select, Static

from twm.models import TerminalType
from twm.tui.controller import TERMINAL_LABELS, TuiController


_FILTER_OPTIONS: list[tuple[str, TerminalType | None]] = [
    ("全部终端", None),
    *((TERMINAL_LABELS[t], t) for t in TerminalType),
]


class ImageGalleryPane(Static):
    """Image gallery — Claude aesthetic."""

    def __init__(self, controller: TuiController, **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller

    def compose(self) -> ComposeResult:
        yield Label("图片库", classes="page-title")
        with Horizontal(classes="field-row"):
            yield Select(
                options=_FILTER_OPTIONS,
                value=None,
                id="gallery-filter",
            )
            yield Button("刷新", id="gallery-refresh")
        yield VerticalScroll(
            DataTable(id="gallery-table"),
            id="gallery-scroll",
        )

    def on_mount(self) -> None:
        table = self.query_one("#gallery-table", DataTable)
        table.add_columns("文件名", "尺寸", "格式", "关联终端")
        self._load_entries()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "gallery-refresh":
            self._load_entries()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "gallery-filter":
            self._load_entries()

    @work(thread=True)
    def _load_entries(self) -> None:
        raw_filter = self.query_one("#gallery-filter", Select).value
        terminal_filter = raw_filter if isinstance(raw_filter, TerminalType) else None
        entries = self._controller.scan_gallery_entries(terminal_filter)
        self.app.call_from_thread(self._render_entries, entries)

    def _render_entries(self, entries: list) -> None:
        table = self.query_one("#gallery-table", DataTable)
        table.clear()
        for entry in entries:
            size_text = f"{entry.width}x{entry.height}" if entry.width else "?"
            terminals_text = ", ".join(
                TERMINAL_LABELS[t] for t in entry.terminals
            )
            table.add_row(
                entry.path.name,
                size_text,
                entry.format_name,
                terminals_text,
            )

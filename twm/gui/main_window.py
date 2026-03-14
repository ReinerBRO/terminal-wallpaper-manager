from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QStackedWidget,
    QStatusBar,
    QWidget,
)

from twm.models import TerminalType

from .about_page import AboutPage
from .controller import GuiController
from .dashboard import DashboardPage
from .image_gallery import ImageGalleryPage
from .scheduler_page import SchedulerPage
from .terminal_settings import TerminalSettingsPage


class MainWindow(QMainWindow):
    """Main macOS-style window with a sidebar and stacked content pages."""

    def __init__(self, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._controller = controller

        self.setWindowTitle("Terminal Wallpaper Manager")
        self.setMinimumSize(800, 600)
        self.resize(1180, 760)

        self._sidebar = QListWidget()
        self._sidebar.setObjectName("sidebar")
        self._sidebar.setFixedWidth(220)
        self._sidebar.currentRowChanged.connect(self._switch_page)

        self._stack = QStackedWidget()
        self._pages: list[QWidget] = []

        self._populate_pages()

        central = QWidget()
        central_layout = QHBoxLayout(central)
        central_layout.setContentsMargins(16, 16, 16, 16)
        central_layout.setSpacing(16)
        central_layout.addWidget(self._sidebar)
        central_layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        status_bar = QStatusBar()
        self.setStatusBar(status_bar)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setFixedWidth(150)
        self._progress.hide()
        status_bar.addPermanentWidget(self._progress)

        self._controller.status_message.connect(self.statusBar().showMessage)
        self._controller.error_raised.connect(self._show_error)
        self._controller.busy_changed.connect(self._set_busy)

        self._applying_styles = False
        self._sidebar.setCurrentRow(0)
        self._apply_palette_styles()

    def _populate_pages(self) -> None:
        page_specs = [
            ("概览", DashboardPage(self._controller)),
            ("Terminal.app 设置", TerminalSettingsPage(TerminalType.TERMINAL, self._controller)),
            ("iTerm2 设置", TerminalSettingsPage(TerminalType.ITERM2, self._controller)),
            ("Ghostty 设置", TerminalSettingsPage(TerminalType.GHOSTTY, self._controller)),
            ("图片库管理", ImageGalleryPage(self._controller)),
            ("定时任务", SchedulerPage(self._controller)),
            ("关于", AboutPage(self._controller)),
        ]

        for title, page in page_specs:
            QListWidgetItem(title, self._sidebar)
            self._stack.addWidget(page)
            self._pages.append(page)

    def _switch_page(self, index: int) -> None:
        if index < 0 or index >= len(self._pages):
            return
        self._stack.setCurrentIndex(index)
        page = self._pages[index]
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def _show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Terminal Wallpaper Manager", message)
        self.statusBar().showMessage(message, 5000)

    def _set_busy(self, busy: bool, message: str) -> None:
        self._progress.setVisible(busy)
        if busy:
            self.statusBar().showMessage(message)
        elif not self.statusBar().currentMessage():
            self.statusBar().clearMessage()

    def changeEvent(self, event) -> None:  # pragma: no cover - Qt event dispatch
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and not self._applying_styles:
            self._apply_palette_styles()

    def _is_dark_mode(self) -> bool:
        palette = self.palette()
        bg = palette.color(QPalette.ColorRole.Window)
        return bg.lightnessF() < 0.5

    def _apply_palette_styles(self) -> None:
        if self._applying_styles:
            return
        self._applying_styles = True
        try:
            dark = self._is_dark_mode()

            if dark:
                bg = "#1C1917"
                card_bg = "#292524"
                sidebar_bg = "#231F1E"
                sidebar_hover = "#332E2B"
                accent = "#E8845C"
                accent_hover = "#F09A76"
                accent_text = "#FFFFFF"
                text = "#F5F0EB"
                muted = "#A8A29E"
                border = "#3D3835"
                input_bg = "#1C1917"
                preview_bg = "#1C1917"
                btn_bg = "#332E2B"
                btn_hover = "#44403C"
                btn_text = "#F5F0EB"
                group_border = "#3D3835"
                dot_ok = "#6EAF6E"
                dot_err = "#D4564A"
            else:
                bg = "#FAF6F1"
                card_bg = "#FFFFFF"
                sidebar_bg = "#F0E8DF"
                sidebar_hover = "#E8DED3"
                accent = "#D4714E"
                accent_hover = "#BF6343"
                accent_text = "#FFFFFF"
                text = "#1A1A1A"
                muted = "#8B7E74"
                border = "#E5DDD4"
                input_bg = "#FFFFFF"
                preview_bg = "#F5EDE4"
                btn_bg = "#F0E8DF"
                btn_hover = "#E5DDD4"
                btn_text = "#3D3530"
                group_border = "#E5DDD4"
                dot_ok = "#5B8C5A"
                dot_err = "#C44B3F"

            font = "Avenir Next"

            self.setStyleSheet(f"""
            * {{
                font-family: "{font}", "SF Pro Text", "Helvetica Neue", sans-serif;
                color: {text};
            }}
            QMainWindow {{
                background: {bg};
            }}

            /* ── Sidebar ── */
            QListWidget#sidebar {{
                background: {sidebar_bg};
                border: 1px solid {border};
                border-radius: 16px;
                outline: none;
                padding: 10px 8px;
                font-size: 13px;
                font-weight: 500;
            }}
            QListWidget#sidebar::item {{
                border-radius: 10px;
                padding: 11px 14px;
                margin: 1px 0;
                color: {muted};
            }}
            QListWidget#sidebar::item:hover {{
                background: {sidebar_hover};
                color: {text};
            }}
            QListWidget#sidebar::item:selected {{
                background: {accent};
                color: {accent_text};
                font-weight: 600;
            }}

            /* ── Cards ── */
            QFrame#card {{
                background: {card_bg};
                border: 1px solid {border};
                border-radius: 16px;
            }}

            /* ── Typography ── */
            QLabel#pageTitle {{
                font-size: 26px;
                font-weight: 700;
                letter-spacing: -0.5px;
                color: {text};
            }}
            QLabel#cardTitle {{
                font-size: 16px;
                font-weight: 600;
                color: {text};
            }}
            QLabel#mutedLabel {{
                color: {muted};
                font-size: 13px;
            }}

            /* ── Image Preview ── */
            QLabel#imagePreview {{
                background: {preview_bg};
                border: 1px solid {border};
                border-radius: 12px;
                padding: 8px;
            }}

            /* ── Buttons ── */
            QPushButton {{
                background: {btn_bg};
                color: {btn_text};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 7px 18px;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background: {btn_hover};
            }}
            QPushButton:pressed {{
                background: {accent};
                color: {accent_text};
                border-color: {accent};
            }}

            /* ── Inputs ── */
            QComboBox, QSpinBox, QLineEdit {{
                background: {input_bg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 13px;
                color: {text};
            }}
            QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{
                border-color: {accent};
            }}
            QComboBox::drop-down {{
                border: none;
                padding-right: 8px;
            }}

            /* ── Sliders ── */
            QSlider::groove:horizontal {{
                height: 4px;
                background: {border};
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                width: 16px;
                height: 16px;
                margin: -6px 0;
                background: {accent};
                border-radius: 8px;
            }}
            QSlider::handle:horizontal:hover {{
                background: {accent_hover};
            }}
            QSlider::sub-page:horizontal {{
                background: {accent};
                border-radius: 2px;
            }}

            /* ── Checkboxes ── */
            QCheckBox {{
                font-size: 13px;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 18px;
                height: 18px;
                border: 2px solid {border};
                border-radius: 5px;
                background: {input_bg};
            }}
            QCheckBox::indicator:checked {{
                background: {accent};
                border-color: {accent};
            }}

            /* ── Group Boxes ── */
            QGroupBox {{
                font-size: 14px;
                font-weight: 600;
                color: {text};
                border: 1px solid {group_border};
                border-radius: 12px;
                margin-top: 12px;
                padding-top: 20px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 16px;
                padding: 0 6px;
                color: {muted};
                font-weight: 500;
            }}

            /* ── Tables ── */
            QTableWidget {{
                background: {card_bg};
                border: 1px solid {border};
                border-radius: 8px;
                gridline-color: {border};
                font-size: 13px;
            }}
            QHeaderView::section {{
                background: {sidebar_bg};
                border: none;
                border-bottom: 1px solid {border};
                padding: 8px 12px;
                font-weight: 600;
                font-size: 12px;
                color: {muted};
            }}

            /* ── Scrollbars ── */
            QScrollBar:vertical {{
                width: 8px;
                background: transparent;
                border: none;
            }}
            QScrollBar::handle:vertical {{
                background: {border};
                border-radius: 4px;
                min-height: 30px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {muted};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
            QScrollBar:horizontal {{
                height: 8px;
                background: transparent;
                border: none;
            }}
            QScrollBar::handle:horizontal {{
                background: {border};
                border-radius: 4px;
                min-width: 30px;
            }}

            /* ── Status Bar ── */
            QStatusBar {{
                background: {bg};
                color: {muted};
                font-size: 12px;
                border-top: 1px solid {border};
            }}
            QProgressBar {{
                background: {border};
                border: none;
                border-radius: 3px;
                height: 6px;
            }}
            QProgressBar::chunk {{
                background: {accent};
                border-radius: 3px;
            }}

            /* ── Splitter ── */
            QSplitter::handle {{
                background: {border};
                width: 1px;
            }}
            """)
        finally:
            self._applying_styles = False

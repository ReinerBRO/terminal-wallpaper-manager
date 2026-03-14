from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from twm import __version__
from twm.models import CAPABILITY_MATRIX, TerminalType

from .controller import GuiController, TERMINAL_LABELS
from .widgets import CardFrame


README_PATH = Path(__file__).resolve().parents[2] / "README.md"


class AboutPage(QWidget):
    """Version, project metadata, and capability matrix."""

    def __init__(self, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._controller = controller

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(16)

        info_card = CardFrame()
        info_layout = QGridLayout(info_card)
        info_layout.setContentsMargins(20, 20, 20, 20)
        info_layout.setHorizontalSpacing(24)
        info_layout.setVerticalSpacing(12)

        title = QLabel("关于")
        title.setObjectName("pageTitle")
        description = QLabel("Terminal Wallpaper Manager 的 GUI 客户端，复用现有 CLI 后端与调度能力。")
        description.setWordWrap(True)
        description.setObjectName("mutedLabel")

        readme_button = QPushButton("打开 README")
        readme_button.clicked.connect(self._open_readme)

        info_layout.addWidget(title, 0, 0, 1, 2)
        info_layout.addWidget(description, 1, 0, 1, 2)
        info_layout.addWidget(QLabel("版本"), 2, 0)
        info_layout.addWidget(QLabel(__version__), 2, 1)
        info_layout.addWidget(QLabel("配置文件"), 3, 0)
        info_layout.addWidget(QLabel(str(self._controller.config_path)), 3, 1)
        info_layout.addWidget(QLabel("项目链接"), 4, 0)
        info_layout.addWidget(readme_button, 4, 1)

        matrix_card = CardFrame()
        matrix_layout = QVBoxLayout(matrix_card)
        matrix_layout.setContentsMargins(20, 20, 20, 20)
        matrix_title = QLabel("能力矩阵")
        matrix_title.setObjectName("cardTitle")
        matrix_layout.addWidget(matrix_title)
        matrix_layout.addWidget(self._build_table())

        root_layout.addWidget(info_card)
        root_layout.addWidget(matrix_card, stretch=1)

    def _build_table(self) -> QTableWidget:
        columns = [
            "终端",
            "Image",
            "Opacity",
            "Fit",
            "Blur",
            "Alignment",
            "Repeat",
            "Reload",
        ]
        table = QTableWidget(len(TerminalType), len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setStretchLastSection(True)

        for row, terminal in enumerate(TerminalType):
            table.setItem(row, 0, QTableWidgetItem(TERMINAL_LABELS[terminal]))
            capability = CAPABILITY_MATRIX[terminal]
            values = [
                capability["image_path"],
                capability["opacity"],
                capability["fit"],
                capability["blur"],
                capability["alignment"],
                capability["repeat"],
                capability["reload"],
            ]
            for column, value in enumerate(values, start=1):
                item = QTableWidgetItem("Yes" if value else "No")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, item)

        table.resizeColumnsToContents()
        return table

    def _open_readme(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(README_PATH)))

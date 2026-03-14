from __future__ import annotations

from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .controller import GuiController, TerminalStatus, summarize_checks
from .widgets import CardFrame, ImagePreviewLabel, StatusDot


class TerminalStatusCard(CardFrame):
    def __init__(self, title: str, controller: GuiController, terminal, parent=None) -> None:
        super().__init__()
        self._controller = controller
        self._terminal = terminal

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        self._title = QLabel(title)
        self._title.setObjectName("cardTitle")
        self._status_dot = StatusDot()
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._status_dot)

        self._state_label = QLabel("等待刷新…")
        self._state_label.setObjectName("mutedLabel")
        self._preview = ImagePreviewLabel()
        self._preview.setMinimumHeight(140)
        self._meta_label = QLabel("暂无图片")
        self._meta_label.setWordWrap(True)
        self._meta_label.setObjectName("mutedLabel")

        actions = QHBoxLayout()
        apply_button = QPushButton("切换")
        apply_button.clicked.connect(
            lambda: self._controller.apply_current_background(self._terminal)
        )
        random_button = QPushButton("随机")
        random_button.clicked.connect(
            lambda: self._controller.randomize_background(self._terminal)
        )
        actions.addWidget(apply_button)
        actions.addWidget(random_button)

        layout.addLayout(header)
        layout.addWidget(self._state_label)
        layout.addWidget(self._preview)
        layout.addWidget(self._meta_label)
        layout.addLayout(actions)

    def update_status(self, status: TerminalStatus) -> None:
        self._status_dot.set_status(status.installed)
        running_text = "运行中" if status.running else "未运行"
        enabled_text = "已启用" if status.enabled else "未启用"
        self._state_label.setText(
            f"{enabled_text} · {running_text} · 图片池 {status.image_count} 张 · 间隔 {status.interval_seconds}s"
        )
        self._preview.set_image(status.current_image)
        self._meta_label.setText(status.current_image or "暂无最近背景图")


class DashboardPage(QWidget):
    """Summary dashboard for backend status and quick actions."""

    def __init__(self, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._cards: dict[object, TerminalStatusCard] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        header_card = CardFrame()
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("概览")
        title.setObjectName("pageTitle")
        subtitle = QLabel("三个终端的安装状态、最近背景图和 doctor 摘要。")
        subtitle.setObjectName("mutedLabel")
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)

        grid_card = CardFrame()
        self._grid_layout = QGridLayout(grid_card)
        self._grid_layout.setContentsMargins(20, 20, 20, 20)
        self._grid_layout.setSpacing(16)

        summary_card = CardFrame()
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(20, 20, 20, 20)
        summary_title = QLabel("Doctor 摘要")
        summary_title.setObjectName("cardTitle")
        self._doctor_summary = QLabel("等待刷新…")
        self._doctor_summary.setWordWrap(True)
        self._doctor_summary.setObjectName("mutedLabel")
        refresh_button = QPushButton("刷新概览")
        refresh_button.clicked.connect(self.refresh)
        summary_layout.addWidget(summary_title)
        summary_layout.addWidget(self._doctor_summary)
        summary_layout.addWidget(refresh_button)

        layout.addWidget(header_card)
        layout.addWidget(grid_card)
        layout.addWidget(summary_card)

        self._controller.dashboard_ready.connect(self._update_dashboard)
        self._controller.config_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self._controller.request_dashboard_refresh()

    def _update_dashboard(self, payload: dict) -> None:
        statuses = payload["statuses"]
        for index, status in enumerate(statuses):
            card = self._cards.get(status.terminal)
            if card is None:
                card = TerminalStatusCard(status.name, self._controller, status.terminal)
                self._cards[status.terminal] = card
                self._grid_layout.addWidget(card, index // 3, index % 3)
            card.update_status(status)

        self._doctor_summary.setText(summarize_checks(payload["checks"]))

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from twm.models import TerminalType

from .controller import GuiController, TERMINAL_LABELS
from .widgets import CardFrame, StatusDot


class SchedulerPage(QWidget):
    """Scheduler controls for the in-process daemon and launchd agent."""

    def __init__(self, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._loading = False

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(16)

        root_layout.addWidget(self._build_header_card())
        root_layout.addWidget(self._build_settings_card())
        root_layout.addWidget(self._build_runtime_card())
        root_layout.addStretch(1)

        self._controller.config_changed.connect(self.refresh)
        self._controller.daemon_state_changed.connect(self._update_daemon_state)
        self._controller.launchd_state_changed.connect(self._update_launchd_state)
        self.refresh()

    def _build_header_card(self) -> CardFrame:
        card = CardFrame()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel("定时任务")
        title.setObjectName("pageTitle")
        subtitle = QLabel("配置每个终端的轮换间隔，并控制 in-process daemon 与 launchd 集成。")
        subtitle.setObjectName("mutedLabel")
        layout.addWidget(title)
        layout.addWidget(subtitle)
        return card

    def _build_settings_card(self) -> CardFrame:
        card = CardFrame()
        layout = QGridLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setHorizontalSpacing(24)

        global_group = QGroupBox("全局调度")
        global_form = QFormLayout(global_group)
        global_form.setSpacing(12)

        self._scheduler_enabled = QCheckBox("配置中标记 scheduler.enabled")
        self._scheduler_enabled.toggled.connect(self._save_settings)
        self._default_interval = QSpinBox()
        self._default_interval.setRange(1, 86_400)
        self._default_interval.setSuffix(" s")
        self._default_interval.valueChanged.connect(self._save_settings)
        self._startup_delay = QSpinBox()
        self._startup_delay.setRange(0, 3_600)
        self._startup_delay.setSuffix(" s")
        self._startup_delay.valueChanged.connect(self._save_settings)

        global_form.addRow("启用标记", self._scheduler_enabled)
        global_form.addRow("默认间隔", self._default_interval)
        global_form.addRow("启动延迟", self._startup_delay)

        terminal_group = QGroupBox("终端轮换间隔")
        terminal_form = QFormLayout(terminal_group)
        terminal_form.setSpacing(12)
        self._terminal_interval_boxes: dict[TerminalType, QSpinBox] = {}
        for terminal in TerminalType:
            box = QSpinBox()
            box.setRange(1, 86_400)
            box.setSuffix(" s")
            box.valueChanged.connect(self._save_settings)
            self._terminal_interval_boxes[terminal] = box
            terminal_form.addRow(TERMINAL_LABELS[terminal], box)

        layout.addWidget(global_group, 0, 0)
        layout.addWidget(terminal_group, 0, 1)
        return card

    def _build_runtime_card(self) -> CardFrame:
        card = CardFrame()
        layout = QGridLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setHorizontalSpacing(24)
        layout.setVerticalSpacing(16)

        daemon_group = QGroupBox("Daemon 控制")
        daemon_layout = QVBoxLayout(daemon_group)
        daemon_layout.setSpacing(12)

        daemon_status_row = QHBoxLayout()
        self._daemon_dot = StatusDot()
        self._daemon_label = QLabel("未运行")
        daemon_status_row.addWidget(self._daemon_dot)
        daemon_status_row.addWidget(self._daemon_label)
        daemon_status_row.addStretch(1)

        daemon_buttons = QHBoxLayout()
        self._start_daemon_button = QPushButton("启动 daemon")
        self._start_daemon_button.clicked.connect(self._controller.start_daemon)
        self._stop_daemon_button = QPushButton("停止 daemon")
        self._stop_daemon_button.clicked.connect(self._controller.stop_daemon)
        daemon_buttons.addWidget(self._start_daemon_button)
        daemon_buttons.addWidget(self._stop_daemon_button)

        daemon_layout.addLayout(daemon_status_row)
        daemon_layout.addLayout(daemon_buttons)

        launchd_group = QGroupBox("launchd 集成")
        launchd_layout = QVBoxLayout(launchd_group)
        launchd_layout.setSpacing(12)

        launchd_status_row = QHBoxLayout()
        self._launchd_dot = StatusDot()
        self._launchd_label = QLabel("未安装")
        launchd_status_row.addWidget(self._launchd_dot)
        launchd_status_row.addWidget(self._launchd_label)
        launchd_status_row.addStretch(1)

        launchd_buttons = QHBoxLayout()
        install_button = QPushButton("安装 launchd")
        install_button.clicked.connect(self._controller.install_launchd_agent)
        uninstall_button = QPushButton("卸载 launchd")
        uninstall_button.clicked.connect(self._controller.uninstall_launchd_agent)
        refresh_button = QPushButton("刷新状态")
        refresh_button.clicked.connect(self.refresh)
        launchd_buttons.addWidget(install_button)
        launchd_buttons.addWidget(uninstall_button)
        launchd_buttons.addWidget(refresh_button)

        launchd_layout.addLayout(launchd_status_row)
        launchd_layout.addLayout(launchd_buttons)

        layout.addWidget(daemon_group, 0, 0)
        layout.addWidget(launchd_group, 0, 1)
        return card

    def refresh(self) -> None:
        self._loading = True
        scheduler = self._controller.scheduler_settings()
        self._scheduler_enabled.setChecked(scheduler.enabled)
        self._default_interval.setValue(scheduler.default_interval_seconds)
        self._startup_delay.setValue(scheduler.startup_delay_seconds)

        for terminal in TerminalType:
            config = self._controller.terminal_config(terminal)
            self._terminal_interval_boxes[terminal].setValue(
                config.effective_interval(scheduler)
            )

        self._update_daemon_state(
            self._controller.daemon_status_text() == "运行中",
            self._controller.daemon_status_text(),
        )
        self._update_launchd_state(self._controller.launchd_status_text())
        self._loading = False

    def _save_settings(self) -> None:
        if self._loading:
            return

        current_config = self._controller.config
        current_scheduler = current_config.scheduler
        updated_scheduler = replace(
            current_scheduler,
            enabled=self._scheduler_enabled.isChecked(),
            default_interval_seconds=self._default_interval.value(),
            startup_delay_seconds=self._startup_delay.value(),
        )
        updated_terminals = []
        for terminal in TerminalType:
            current = current_config.get_terminal(terminal)
            if current is None:
                continue
            updated_terminals.append(
                replace(current, interval_seconds=self._terminal_interval_boxes[terminal].value())
            )

        self._controller.replace_app_config(
            replace(
                current_config,
                scheduler=updated_scheduler,
                terminals=tuple(updated_terminals),
            )
        )

    def _update_daemon_state(self, running: bool, message: str) -> None:
        self._daemon_dot.set_status(running)
        self._daemon_label.setText(message)
        self._start_daemon_button.setEnabled(not running)
        self._stop_daemon_button.setEnabled(running)

    def _update_launchd_state(self, message: str) -> None:
        self._launchd_dot.set_status(message == "已安装并已加载")
        self._launchd_label.setText(message)

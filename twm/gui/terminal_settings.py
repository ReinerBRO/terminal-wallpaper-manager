from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QSpacerItem,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from twm.backends import create_backend
from twm.models import CAPABILITY_MATRIX, FitMode, RandomStrategy, TerminalType

from .controller import GuiController, TERMINAL_LABELS
from .widgets import CardFrame, ImagePreviewDialog, ImagePreviewLabel, StatusDot


UNSUPPORTED_TOOLTIP = "此终端不支持该参数"

FIT_MODE_LABELS = {
    FitMode.CONTAIN: "contain (适应)",
    FitMode.COVER: "cover (裁剪填充)",
    FitMode.FILL: "fill (拉伸)",
    FitMode.TILE: "tile (平铺)",
    FitMode.CENTER: "center (居中)",
    FitMode.BLUR_FILL: "blur fill (模糊填充)",
}


class TerminalSettingsPage(QWidget):
    """Reusable terminal configuration page."""

    def __init__(self, terminal: TerminalType, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._terminal = terminal
        self._controller = controller
        self._loading = False
        self._current_image_path: str | None = None

        self._capabilities = CAPABILITY_MATRIX[terminal]

        # Must be set before _build_summary_card() which may assign a real QComboBox
        self._session_combo: QComboBox | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(16)

        root_layout.addWidget(self._build_summary_card())
        root_layout.addWidget(self._build_settings_card(), stretch=1)

        self._controller.config_changed.connect(self.refresh)

        if self._terminal == TerminalType.ITERM2:
            self._controller.iterm2_sessions_ready.connect(self._update_session_list)

        self.refresh()

    def _build_summary_card(self) -> CardFrame:
        card = CardFrame()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)

        title_layout = QVBoxLayout()
        title = QLabel(TERMINAL_LABELS[self._terminal])
        title.setObjectName("pageTitle")
        subtitle = QLabel("后端状态、快速操作和当前背景预览")
        subtitle.setObjectName("mutedLabel")

        status_row = QHBoxLayout()
        self._install_dot = StatusDot()
        self._install_label = QLabel("检测中…")
        self._install_label.setObjectName("mutedLabel")
        status_row.addWidget(self._install_dot)
        status_row.addWidget(self._install_label)
        status_row.addStretch(1)

        title_layout.addWidget(title)
        title_layout.addWidget(subtitle)
        title_layout.addLayout(status_row)

        # iTerm2: session selector row
        if self._terminal == TerminalType.ITERM2:
            session_row = QHBoxLayout()
            session_label = QLabel("目标会话")
            session_label.setObjectName("mutedLabel")
            self._session_combo = QComboBox()
            self._session_combo.addItem("当前会话", None)
            self._session_combo.addItem("所有会话", "__all__")
            self._session_combo.setMinimumWidth(200)
            refresh_btn = QPushButton("刷新会话")
            refresh_btn.clicked.connect(self._controller.request_iterm2_sessions)
            session_row.addWidget(session_label)
            session_row.addWidget(self._session_combo, stretch=1)
            session_row.addWidget(refresh_btn)
            title_layout.addLayout(session_row)

        action_layout = QVBoxLayout()
        self._apply_button = QPushButton("立即应用")
        self._apply_button.clicked.connect(
            lambda: self._controller.apply_current_background(
                self._terminal, self._selected_session_id()
            )
        )
        self._random_button = QPushButton("随机切换")
        self._random_button.clicked.connect(
            lambda: self._controller.randomize_background(
                self._terminal, self._selected_session_id()
            )
        )
        self._preview_button = QPushButton("查看大图")
        self._preview_button.clicked.connect(self._open_preview_dialog)

        action_layout.addWidget(self._apply_button)
        action_layout.addWidget(self._random_button)
        action_layout.addWidget(self._preview_button)
        action_layout.addStretch(1)

        layout.addLayout(title_layout, stretch=1)
        layout.addLayout(action_layout)
        return card

    def _build_settings_card(self) -> CardFrame:
        card = CardFrame()
        layout = QGridLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setHorizontalSpacing(20)
        layout.setVerticalSpacing(16)

        layout.addWidget(self._build_form_panel(), 0, 0, 1, 2)
        layout.addWidget(self._build_directory_panel(), 1, 0)
        layout.addWidget(self._build_preview_panel(), 1, 1)
        layout.setColumnStretch(0, 3)
        layout.setColumnStretch(1, 2)
        return card

    def _build_form_panel(self) -> QGroupBox:
        group = QGroupBox("基础设置")
        form = QFormLayout(group)
        form.setSpacing(12)

        self._enabled_checkbox = QCheckBox("启用该终端")
        self._enabled_checkbox.toggled.connect(self._save_terminal_config)
        form.addRow("状态", self._enabled_checkbox)

        self._strategy_combo = QComboBox()
        for strategy in RandomStrategy:
            self._strategy_combo.addItem(strategy.value, strategy.value)
        self._strategy_combo.currentIndexChanged.connect(self._save_terminal_config)
        form.addRow("随机策略", self._strategy_combo)

        opacity_row = QHBoxLayout()
        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(0, 100)
        self._opacity_slider.valueChanged.connect(self._update_opacity_label)
        self._opacity_slider.sliderReleased.connect(self._save_and_apply)
        self._opacity_value = QLabel("1.00")
        opacity_row.addWidget(self._opacity_slider, stretch=1)
        opacity_row.addWidget(self._opacity_value)
        self._opacity_caption = QLabel("透明度")
        form.addRow(self._opacity_caption, opacity_row)

        self._fit_combo = QComboBox()
        for fit_mode in FitMode:
            self._fit_combo.addItem(FIT_MODE_LABELS.get(fit_mode, fit_mode.value), fit_mode.value)
        self._fit_combo.currentIndexChanged.connect(self._save_and_apply)
        self._fit_caption = QLabel("填充模式")
        form.addRow(self._fit_caption, self._fit_combo)

        blur_row = QHBoxLayout()
        self._blur_slider = QSlider(Qt.Orientation.Horizontal)
        self._blur_slider.setRange(0, 100)
        self._blur_slider.valueChanged.connect(self._update_blur_label)
        self._blur_slider.sliderReleased.connect(self._save_and_apply)
        self._blur_value = QLabel("0")
        blur_row.addWidget(self._blur_slider, stretch=1)
        blur_row.addWidget(self._blur_value)
        self._blur_caption = QLabel("模糊")
        form.addRow(self._blur_caption, blur_row)

        backend_box = self._build_backend_fields()
        form.addRow(backend_box)
        return group

    def _build_backend_fields(self) -> QGroupBox:
        group = QGroupBox("终端特定配置")
        layout = QFormLayout(group)
        layout.setSpacing(12)

        self._profile_edit = QLineEdit()
        self._profile_edit.editingFinished.connect(self._save_terminal_config)
        self._profile_guid_edit = QLineEdit()
        self._profile_guid_edit.editingFinished.connect(self._save_terminal_config)
        self._config_path_edit = QLineEdit()
        self._config_path_edit.editingFinished.connect(self._save_terminal_config)
        self._config_path_button = QPushButton("选择配置文件")
        self._config_path_button.clicked.connect(self._choose_backend_config_path)

        config_path_row = QHBoxLayout()
        config_path_row.addWidget(self._config_path_edit, stretch=1)
        config_path_row.addWidget(self._config_path_button)

        self._profile_label = QLabel("Profile")
        self._profile_guid_label = QLabel("Profile GUID")
        self._config_path_label = QLabel("Ghostty 配置")

        layout.addRow(self._profile_label, self._profile_edit)
        layout.addRow(self._profile_guid_label, self._profile_guid_edit)
        layout.addRow(self._config_path_label, config_path_row)

        if self._terminal == TerminalType.TERMINAL:
            self._profile_guid_edit.setVisible(False)
            self._profile_guid_label.setVisible(False)
            self._config_path_edit.setVisible(False)
            self._config_path_button.setVisible(False)
            self._config_path_label.setVisible(False)
        elif self._terminal == TerminalType.ITERM2:
            self._config_path_edit.setVisible(False)
            self._config_path_button.setVisible(False)
            self._config_path_label.setVisible(False)
        else:
            self._profile_edit.setVisible(False)
            self._profile_guid_edit.setVisible(False)
            self._profile_label.setVisible(False)
            self._profile_guid_label.setVisible(False)

        return group

    def _build_directory_panel(self) -> QGroupBox:
        group = QGroupBox("图片目录")
        layout = QVBoxLayout(group)
        layout.setSpacing(12)

        self._directory_list = QListWidget()
        self._directory_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        button_row = QHBoxLayout()
        add_button = QPushButton("添加目录")
        add_button.clicked.connect(self._add_directory)
        remove_button = QPushButton("移除选中")
        remove_button.clicked.connect(self._remove_directory)
        button_row.addWidget(add_button)
        button_row.addWidget(remove_button)
        button_row.addItem(
            QSpacerItem(
                20,
                20,
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Minimum,
            )
        )

        layout.addWidget(self._directory_list, stretch=1)
        layout.addLayout(button_row)
        return group

    def _build_preview_panel(self) -> QGroupBox:
        group = QGroupBox("当前背景预览")
        layout = QVBoxLayout(group)
        layout.setSpacing(12)

        self._preview_label = ImagePreviewLabel()
        self._preview_path = QLabel("暂无背景图")
        self._preview_path.setWordWrap(True)
        self._preview_path.setObjectName("mutedLabel")

        layout.addWidget(self._preview_label, stretch=1)
        layout.addWidget(self._preview_path)
        return group

    def refresh(self) -> None:
        self._loading = True
        config = self._controller.terminal_config(self._terminal)
        backend = create_backend(config, dry_run=True)

        self._enabled_checkbox.setChecked(config.enabled)
        self._set_combo_value(self._strategy_combo, config.strategy.value)
        self._set_combo_value(self._fit_combo, config.background.fit.value)

        self._opacity_slider.setValue(int((config.background.opacity or 0.0) * 100))
        self._blur_slider.setValue(int(config.background.blur or 0.0))
        self._update_opacity_label()
        self._update_blur_label()

        self._profile_edit.setText(config.profile or "")
        self._profile_guid_edit.setText(config.profile_guid or "")
        self._config_path_edit.setText(config.config_path or "")

        self._directory_list.clear()
        for directory in config.images:
            QListWidgetItem(directory, self._directory_list)

        self._apply_capability_state()

        self._install_dot.set_status(backend.is_installed())
        self._install_label.setText("已安装" if backend.is_installed() else "未安装")

        self._current_image_path = self._controller.current_image_for_terminal(self._terminal)
        self._preview_label.set_image(self._current_image_path)
        self._preview_path.setText(self._current_image_path or "暂无背景图")
        self._preview_button.setEnabled(self._current_image_path is not None)
        self._loading = False

    def _set_combo_value(self, combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _apply_capability_state(self) -> None:
        self._set_supported(self._opacity_slider, self._opacity_caption, self._capabilities["opacity"])
        self._set_supported(self._fit_combo, self._fit_caption, self._capabilities["fit"])
        self._set_supported(self._blur_slider, self._blur_caption, self._capabilities["blur"])

    def _set_supported(self, widget, label: QLabel, supported: bool) -> None:
        widget.setEnabled(supported)
        tooltip = "" if supported else UNSUPPORTED_TOOLTIP
        widget.setToolTip(tooltip)
        label.setToolTip(tooltip)

    def _update_opacity_label(self) -> None:
        self._opacity_value.setText(f"{self._opacity_slider.value() / 100:.2f}")

    def _update_blur_label(self) -> None:
        self._blur_value.setText(str(self._blur_slider.value()))

    def _save_terminal_config(self) -> None:
        if self._loading:
            return

        config = self._controller.terminal_config(self._terminal)
        updated_background = replace(
            config.background,
            opacity=self._opacity_slider.value() / 100,
            fit=FitMode(self._fit_combo.currentData()),
            blur=float(self._blur_slider.value()),
        )
        updated = replace(
            config,
            enabled=self._enabled_checkbox.isChecked(),
            images=tuple(
                self._directory_list.item(index).text()
                for index in range(self._directory_list.count())
            ),
            strategy=RandomStrategy(self._strategy_combo.currentData()),
            profile=self._text_or_none(self._profile_edit),
            profile_guid=self._text_or_none(self._profile_guid_edit),
            config_path=self._text_or_none(self._config_path_edit),
            background=updated_background,
        )
        self._controller.replace_terminal_config(self._terminal, updated)

    def _save_and_apply(self) -> None:
        self._save_terminal_config()
        self._controller.apply_current_background(
            self._terminal, self._selected_session_id()
        )

    def _selected_session_id(self) -> str | None:
        if self._session_combo is None:
            return None
        return self._session_combo.currentData()

    def _update_session_list(self, sessions) -> None:
        if self._session_combo is None:
            return
        current_data = self._session_combo.currentData()
        self._session_combo.clear()
        self._session_combo.addItem("当前会话", None)
        self._session_combo.addItem("所有会话", "__all__")
        for info in sessions:
            label = f"窗口{info.window_index + 1} / 标签{info.tab_index + 1} / {info.session_name}"
            if info.is_current:
                label += " (当前)"
            self._session_combo.addItem(label, info.session_id)
        # Restore previous selection if still valid
        idx = self._session_combo.findData(current_data)
        if idx >= 0:
            self._session_combo.setCurrentIndex(idx)

    def _text_or_none(self, widget: QLineEdit) -> str | None:
        text = widget.text().strip()
        return text or None

    def _add_directory(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self,
            "选择图片目录",
            str(Path.home()),
        )
        if not directory:
            return

        existing = {
            self._directory_list.item(index).text()
            for index in range(self._directory_list.count())
        }
        if directory not in existing:
            QListWidgetItem(directory, self._directory_list)
            self._save_terminal_config()

    def _remove_directory(self) -> None:
        row = self._directory_list.currentRow()
        if row < 0:
            return
        self._directory_list.takeItem(row)
        self._save_terminal_config()

    def _choose_backend_config_path(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "选择 Ghostty 配置文件",
            str(Path.home() / ".config" / "ghostty" / "config"),
        )
        if not path:
            return
        self._config_path_edit.setText(path)
        self._save_terminal_config()

    def _open_preview_dialog(self) -> None:
        if self._current_image_path is None:
            return
        dialog = ImagePreviewDialog(self._current_image_path, parent=self)
        dialog.exec()

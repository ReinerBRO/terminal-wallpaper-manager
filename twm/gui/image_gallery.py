from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from twm.models import TerminalType
from twm.utils.image_scanner import SUPPORTED_EXTENSIONS

from .controller import GalleryEntry, GuiController, TERMINAL_LABELS
from .widgets import CardFrame, ImagePreviewDialog, ImagePreviewLabel


class GalleryListWidget(QListWidget):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(160, 120))
        self.setGridSize(QSize(190, 170))
        self.setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DropOnly)
        self.setSpacing(8)

    def dragEnterEvent(self, event) -> None:  # pragma: no cover - Qt DnD
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # pragma: no cover - Qt DnD
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # pragma: no cover - Qt DnD
        if not event.mimeData().hasUrls():
            super().dropEvent(event)
            return

        paths: list[Path] = []
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.suffix.lower() in SUPPORTED_EXTENSIONS:
                paths.append(path)

        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()


class ImageGalleryPage(QWidget):
    """Adaptive thumbnail gallery with metadata and drag-and-drop import."""

    def __init__(self, controller: GuiController, parent=None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._selected_terminal: TerminalType | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(16)

        header_card = CardFrame()
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("图片库")
        title.setObjectName("pageTitle")
        subtitle = QLabel("按终端筛选、查看缩略图并通过拖拽导入图片。")
        subtitle.setObjectName("mutedLabel")

        controls = QHBoxLayout()
        controls.addWidget(QLabel("终端筛选"))
        self._filter_combo = QComboBox()
        self._filter_combo.addItem("全部终端", None)
        for terminal in TerminalType:
            self._filter_combo.addItem(TERMINAL_LABELS[terminal], terminal.value)
        self._filter_combo.currentIndexChanged.connect(self.refresh)
        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self.refresh)
        controls.addWidget(self._filter_combo)
        controls.addWidget(refresh_button)
        controls.addStretch(1)

        self._drop_hint = QLabel("拖拽图片到下方网格可导入到当前终端的首个图片目录。")
        self._drop_hint.setObjectName("mutedLabel")
        self._drop_hint.setWordWrap(True)

        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        header_layout.addLayout(controls)
        header_layout.addWidget(self._drop_hint)

        content_card = CardFrame()
        content_layout = QVBoxLayout(content_card)
        content_layout.setContentsMargins(20, 20, 20, 20)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self._gallery_list = GalleryListWidget()
        self._gallery_list.files_dropped.connect(self._import_dropped_files)
        self._gallery_list.currentItemChanged.connect(self._update_details)
        self._gallery_list.itemDoubleClicked.connect(self._open_current_preview)

        details_panel = QWidget()
        details_layout = QVBoxLayout(details_panel)
        details_layout.setContentsMargins(8, 8, 8, 8)
        details_layout.setSpacing(12)

        detail_title = QLabel("图片详情")
        detail_title.setObjectName("cardTitle")
        self._detail_preview = ImagePreviewLabel()
        self._detail_path = QLabel("未选择图片")
        self._detail_path.setWordWrap(True)
        self._detail_path.setObjectName("mutedLabel")
        self._detail_size = QLabel("尺寸: -")
        self._detail_format = QLabel("格式: -")
        self._detail_terminals = QLabel("终端: -")
        self._preview_button = QPushButton("预览大图")
        self._preview_button.clicked.connect(self._open_current_preview)
        self._preview_button.setEnabled(False)

        details_layout.addWidget(detail_title)
        details_layout.addWidget(self._detail_preview, stretch=1)
        details_layout.addWidget(self._detail_path)
        details_layout.addWidget(self._detail_size)
        details_layout.addWidget(self._detail_format)
        details_layout.addWidget(self._detail_terminals)
        details_layout.addWidget(self._preview_button)
        details_layout.addStretch(1)

        splitter.addWidget(self._gallery_list)
        splitter.addWidget(details_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        content_layout.addWidget(splitter)

        root_layout.addWidget(header_card)
        root_layout.addWidget(content_card, stretch=1)

        self._controller.gallery_ready.connect(self._populate_gallery)
        self._controller.config_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        terminal = self._current_terminal_filter()
        self._selected_terminal = terminal
        if terminal is None:
            self._drop_hint.setText("当前显示全部终端。若要拖拽导入，请先切换到一个具体终端。")
        else:
            self._drop_hint.setText(
                f"当前导入目标：{TERMINAL_LABELS[terminal]} 的首个图片目录。"
            )
        self._controller.request_gallery_refresh(terminal)

    def _populate_gallery(self, entries: list[GalleryEntry]) -> None:
        self._gallery_list.clear()
        for entry in entries:
            item = QListWidgetItem(entry.path.name)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(str(entry.path))
            item.setIcon(self._build_icon(entry.path))
            self._gallery_list.addItem(item)

        if entries:
            self._gallery_list.setCurrentRow(0)
        else:
            self._clear_details()

    def _build_icon(self, path: Path) -> QIcon:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return QIcon()
        scaled = pixmap.scaled(
            160,
            120,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        return QIcon(scaled)

    def _update_details(self, current: QListWidgetItem | None) -> None:
        if current is None:
            self._clear_details()
            return

        entry = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry, GalleryEntry):
            self._clear_details()
            return

        self._detail_preview.set_image(entry.path)
        self._detail_path.setText(str(entry.path))
        self._detail_size.setText(f"尺寸: {entry.width} × {entry.height}")
        self._detail_format.setText(f"格式: {entry.format_name}")
        self._detail_terminals.setText(
            "终端: " + ", ".join(TERMINAL_LABELS[item] for item in entry.terminals)
        )
        self._preview_button.setEnabled(True)

    def _clear_details(self) -> None:
        self._detail_preview.set_image(None)
        self._detail_path.setText("未选择图片")
        self._detail_size.setText("尺寸: -")
        self._detail_format.setText("格式: -")
        self._detail_terminals.setText("终端: -")
        self._preview_button.setEnabled(False)

    def _open_current_preview(self) -> None:
        current = self._gallery_list.currentItem()
        if current is None:
            return
        entry = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry, GalleryEntry):
            return
        dialog = ImagePreviewDialog(entry.path, parent=self)
        dialog.exec()

    def _current_terminal_filter(self) -> TerminalType | None:
        data = self._filter_combo.currentData()
        if data is None:
            return None
        return TerminalType(data)

    def _import_dropped_files(self, paths: list[Path]) -> None:
        terminal = self._current_terminal_filter()
        if terminal is None:
            self._controller.error_raised.emit("请先选择一个终端，再拖拽导入图片。")
            return
        self._controller.import_images(terminal, paths)

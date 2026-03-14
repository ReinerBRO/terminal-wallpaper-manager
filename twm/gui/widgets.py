from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QVBoxLayout,
)


class CardFrame(QFrame):
    """Simple rounded container styled by the main window stylesheet."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self.setFrameShape(QFrame.Shape.StyledPanel)


class StatusDot(QLabel):
    """Small green/red dot used for installation status."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(12, 12)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status(False)

    def set_status(self, ok: bool) -> None:
        color = "#5B8C5A" if ok else "#C44B3F"
        self.setStyleSheet(
            f"background-color: {color}; border-radius: 6px; min-width: 12px; min-height: 12px;"
        )


class ImagePreviewLabel(QLabel):
    """Aspect-fit preview label for thumbnails and detail panes."""

    def __init__(self, empty_text: str = "暂无图片") -> None:
        super().__init__(empty_text)
        self._pixmap: QPixmap | None = None
        self._empty_text = empty_text
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(160)
        self.setWordWrap(True)
        self.setObjectName("imagePreview")

    def set_image(self, image_path: str | Path | None) -> None:
        if image_path is None:
            self._pixmap = None
            self.setText(self._empty_text)
            self.setPixmap(QPixmap())
            return

        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            self._pixmap = None
            self.setText(f"无法加载图片\n{image_path}")
            self.setPixmap(QPixmap())
            return

        self._pixmap = pixmap
        self._update_scaled_pixmap()

    def resizeEvent(self, event) -> None:  # pragma: no cover - Qt repaint
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def _update_scaled_pixmap(self) -> None:
        if self._pixmap is None:
            return

        scaled = self._pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)
        self.setText("")


class ImagePreviewDialog(QDialog):
    """Large image preview with a simple zoom slider."""

    def __init__(self, image_path: str | Path, title: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self._image_path = Path(image_path)
        self._pixmap = QPixmap(str(self._image_path))
        self.setWindowTitle(title or self._image_path.name)
        self.resize(900, 650)

        layout = QVBoxLayout(self)

        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(self._image_label)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("缩放"))
        self._zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self._zoom_slider.setRange(25, 200)
        self._zoom_slider.setValue(100)
        self._zoom_slider.valueChanged.connect(self._refresh_pixmap)
        controls.addWidget(self._zoom_slider)

        layout.addWidget(scroll_area, stretch=1)
        layout.addLayout(controls)

        self._refresh_pixmap()

    def _refresh_pixmap(self) -> None:
        if self._pixmap.isNull():
            self._image_label.setText(f"无法加载图片\n{self._image_path}")
            self._image_label.setPixmap(QPixmap())
            return

        factor = self._zoom_slider.value() / 100
        target_width = max(int(self._pixmap.width() * factor), 1)
        target_height = max(int(self._pixmap.height() * factor), 1)
        scaled = self._pixmap.scaled(
            target_width,
            target_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._image_label.setPixmap(scaled)

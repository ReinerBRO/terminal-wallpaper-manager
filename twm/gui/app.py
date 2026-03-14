from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

if __package__ in {None, ""}:  # pragma: no cover - direct script execution
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    from twm.gui.controller import GuiController
    from twm.gui.main_window import MainWindow
else:
    from .controller import GuiController
    from .main_window import MainWindow

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QStyle,
    QStyleFactory,
    QSystemTrayIcon,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])

    application = QApplication(sys.argv[:1] + args.qt_args)
    application.setApplicationName("Terminal Wallpaper Manager")
    application.setOrganizationName("twm")
    _apply_macos_style(application)

    app_icon = _load_app_icon(application)
    application.setWindowIcon(app_icon)

    controller = GuiController(config_path=args.config)
    window = MainWindow(controller)
    window.setWindowIcon(app_icon)
    tray_icon = _create_tray_icon(window, app_icon)
    window.show()

    exit_code = application.exec()
    if tray_icon is not None:
        tray_icon.hide()
    return exit_code


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Terminal Wallpaper Manager GUI")
    parser.add_argument("--config", help="Optional config.yaml path")
    parser.add_argument(
        "qt_args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded to Qt after '--'.",
    )
    return parser.parse_args(argv)


def _resolve_resources_dir() -> Path:
    if getattr(sys, "frozen", False):
        resource_path = os.environ.get("RESOURCEPATH")
        if resource_path:
            return Path(resource_path)
        return Path(sys.executable).resolve().parents[1] / "Resources"
    return PROJECT_ROOT / "resources"


RESOURCES_DIR = _resolve_resources_dir()


def _apply_macos_style(application: QApplication) -> None:
    available_styles = {name.lower(): name for name in QStyleFactory.keys()}
    for style_name in ("macintosh", "macos"):
        if style_name in available_styles:
            application.setStyle(available_styles[style_name])
            return


def _load_app_icon(application: QApplication) -> QIcon:
    icon_path = RESOURCES_DIR / "icon.icns"
    icon = QIcon(str(icon_path))
    if not icon.isNull():
        return icon
    return application.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)


def _create_tray_icon(window: MainWindow, icon: QIcon) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None

    tray = QSystemTrayIcon(icon, window)
    menu = QMenu(window)

    show_action = QAction("显示主窗口", menu)
    show_action.triggered.connect(window.showNormal)
    show_action.triggered.connect(window.raise_)
    show_action.triggered.connect(window.activateWindow)

    hide_action = QAction("隐藏主窗口", menu)
    hide_action.triggered.connect(window.hide)

    quit_action = QAction("退出", menu)
    quit_action.triggered.connect(QApplication.instance().quit)

    menu.addAction(show_action)
    menu.addAction(hide_action)
    menu.addSeparator()
    menu.addAction(quit_action)
    tray.setContextMenu(menu)
    tray.setToolTip("Terminal Wallpaper Manager")
    tray.activated.connect(lambda reason: _handle_tray_activation(window, reason))
    tray.show()
    return tray


def _handle_tray_activation(window: MainWindow, reason: QSystemTrayIcon.ActivationReason) -> None:
    if reason != QSystemTrayIcon.ActivationReason.Trigger:
        return

    if window.isVisible():
        window.hide()
        return

    window.showNormal()
    window.raise_()
    window.activateWindow()


if __name__ == "__main__":  # pragma: no cover - manual launch
    raise SystemExit(main())

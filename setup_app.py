from __future__ import annotations

from pathlib import Path

from setuptools import setup

from twm import __version__


ROOT = Path(__file__).resolve().parent
RESOURCE_DIR = ROOT / "resources"

APP = ["twm/gui/app.py"]
DATA_FILES = ["config.example.yaml"]
RESOURCES = []
for resource_name in ("icon.icns", "dmg-background.png"):
    resource_path = RESOURCE_DIR / resource_name
    if resource_path.exists():
        RESOURCES.append(str(resource_path))

OPTIONS = {
    "argv_emulation": False,
    "iconfile": str(RESOURCE_DIR / "icon.icns"),
    "plist": {
        "CFBundleName": "Terminal Wallpaper Manager",
        "CFBundleDisplayName": "Terminal Wallpaper Manager",
        "CFBundleShortVersionString": __version__,
        "CFBundleIdentifier": "com.twm.app",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
    },
    "packages": ["twm", "PySide6"],
    "includes": ["twm.gui"],
    "resources": RESOURCES,
}


setup(
    app=APP,
    data_files=DATA_FILES,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)

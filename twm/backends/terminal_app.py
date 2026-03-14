from __future__ import annotations

import json
import plistlib
import shutil
import subprocess
from pathlib import Path

from twm.backends.base import BackendError, TerminalBackend
from twm.models import BackgroundSettings, CAPABILITY_MATRIX, TerminalType


class TerminalAppBackend(TerminalBackend):
    """Terminal.app backend.

    Terminal.app does not expose rich background-image controls in its AppleScript
    dictionary. twm therefore updates the profile-scoped
    `BackgroundImageBookmark` value in `com.apple.Terminal.plist` and then uses
    AppleScript to re-apply the profile to existing tabs.
    """

    preferences_file = Path("~/Library/Preferences/com.apple.Terminal.plist").expanduser()
    app_candidates = (
        Path("/System/Applications/Utilities/Terminal.app"),
        Path("/Applications/Utilities/Terminal.app"),
    )

    def __init__(self, profile_name: str = "Basic", dry_run: bool = False) -> None:
        super().__init__(dry_run=dry_run)
        self.profile_name = profile_name
        self._needs_reload = False

    def name(self) -> str:
        return "Terminal.app"

    def is_installed(self) -> bool:
        return any(candidate.exists() for candidate in self.app_candidates)

    def is_running(self) -> bool:
        result = subprocess.run(
            ["pgrep", "-x", "Terminal"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0

    def apply_background(self, settings: BackgroundSettings) -> bool:
        self._warn_on_unsupported_settings(settings)
        if not self.is_installed():
            raise BackendError("Terminal.app is not installed.")

        if not self.preferences_file.exists():
            raise BackendError(
                f"Terminal preferences file does not exist: {self.preferences_file}"
            )

        if self.dry_run:
            self.logger.info(
                "[dry-run] Would update Terminal.app profile %s with image %s",
                self.profile_name,
                settings.image_path,
            )
            self._needs_reload = True
            return True

        preferences = self._load_preferences()
        profile = self._get_profile(preferences)

        if settings.enabled and settings.image_path:
            bookmark = self._create_bookmark(Path(settings.image_path).expanduser())
            profile["BackgroundImageBookmark"] = bookmark
        else:
            profile.pop("BackgroundImageBookmark", None)

        self._write_preferences(preferences)
        self._needs_reload = True
        return True

    def get_capabilities(self) -> dict[str, bool]:
        return CAPABILITY_MATRIX[TerminalType.TERMINAL]

    def setup_new_window_hook(self) -> str:
        return (
            'if [ "$TERM_PROGRAM" = "Apple_Terminal" ] && command -v twm >/dev/null 2>&1; '
            'then twm random --terminal terminal >/dev/null 2>&1 || true; fi'
        )

    def reload_if_needed(self) -> bool:
        if not self._needs_reload:
            return True
        if self.dry_run:
            return True
        if not self.is_running():
            self.logger.debug(
                "Terminal.app is not running; updated profile will be used by future windows."
            )
            self._needs_reload = False
            return True

        safe_profile_name = self.profile_name.replace('"', '\\"')
        apple_script = f"""
        tell application "Terminal"
            repeat with current_window in windows
                repeat with current_tab in tabs of current_window
                    set current settings of current_tab to settings set "{safe_profile_name}"
                end repeat
            end repeat
        end tell
        """
        completed = subprocess.run(
            ["osascript", "-e", apple_script],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise BackendError(
                "Failed to refresh Terminal.app windows with AppleScript: "
                f"{completed.stderr.strip()}"
            )

        self._needs_reload = False
        return True

    def _warn_on_unsupported_settings(self, settings: BackgroundSettings) -> None:
        if settings.opacity is not None:
            self.logger.debug("Terminal.app does not support image opacity control.")
        if settings.blur is not None:
            self.logger.debug("Terminal.app does not support image blur control.")
        if settings.fit.value != "contain":
            self.logger.debug("Terminal.app does not support image fit mode control.")
        if settings.alignment != "center":
            self.logger.debug("Terminal.app does not support image alignment control.")
        if settings.repeat:
            self.logger.debug("Terminal.app does not support image repeat control.")

    def _load_preferences(self) -> dict:
        with self.preferences_file.open("rb") as handle:
            return plistlib.load(handle)

    def _get_profile(self, preferences: dict) -> dict:
        window_settings = preferences.get("Window Settings")
        if not isinstance(window_settings, dict):
            raise BackendError("Terminal preferences do not contain 'Window Settings'.")

        profile = window_settings.get(self.profile_name)
        if not isinstance(profile, dict):
            raise BackendError(
                f"Terminal settings set '{self.profile_name}' was not found."
            )
        return profile

    def _write_preferences(self, preferences: dict) -> None:
        with self.preferences_file.open("wb") as handle:
            plistlib.dump(preferences, handle, fmt=plistlib.FMT_BINARY, sort_keys=False)

        subprocess.run(["killall", "cfprefsd"], check=False, capture_output=True)

    def _create_bookmark(self, image_path: Path) -> bytes:
        if not image_path.exists():
            raise BackendError(f"Image file does not exist: {image_path}")
        if shutil.which("swift") is None:
            raise BackendError(
                "Swift is required to generate Terminal.app background bookmarks."
            )

        quoted_path = json.dumps(str(image_path))
        script = f"""
import Foundation

let path = {quoted_path}
let url = URL(fileURLWithPath: path)
do {{
    let data = try url.bookmarkData(
        options: [.minimalBookmark],
        includingResourceValuesForKeys: nil,
        relativeTo: nil
    )
    FileHandle.standardOutput.write(data)
}} catch {{
    FileHandle.standardError.write(Data(String(describing: error).utf8))
    exit(1)
}}
"""
        completed = subprocess.run(
            ["swift", "-"],
            input=script.encode("utf-8"),
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise BackendError(
                "Failed to generate Terminal.app bookmark data: "
                f"{completed.stderr.decode('utf-8', errors='replace').strip()}"
            )

        return completed.stdout

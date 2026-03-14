from __future__ import annotations

import plistlib
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import iterm2

from twm.backends.base import BackendError, TerminalBackend
from twm.models import BackgroundSettings, CAPABILITY_MATRIX, FitMode, TerminalType
from twm.utils.image_processor import blur_fill_composite


@dataclass(frozen=True)
class Iterm2SessionInfo:
    session_id: str
    session_name: str
    window_index: int
    tab_index: int
    is_current: bool


class Iterm2Backend(TerminalBackend):
    """iTerm2 backend: Python API for live updates + plist for persistence."""

    preferences_file = Path("~/Library/Preferences/com.googlecode.iterm2.plist").expanduser()
    app_candidates = (
        Path("/Applications/iTerm.app"),
        Path("/Applications/iTerm2.app"),
        Path("~/Applications/iTerm 2.app").expanduser(),
        Path("~/Applications/iTerm.app").expanduser(),
    )

    FIT_MODE_MAP = {
        FitMode.FILL: 0,      # stretch
        FitMode.TILE: 1,      # tile
        FitMode.COVER: 2,     # aspect-fill
        FitMode.CONTAIN: 3,   # aspect-fit
    }

    PYTHON_API_FIT_MAP = {
        FitMode.FILL: iterm2.BackgroundImageMode.STRETCH,
        FitMode.TILE: iterm2.BackgroundImageMode.TILE,
        FitMode.COVER: iterm2.BackgroundImageMode.ASPECT_FILL,
        FitMode.CONTAIN: iterm2.BackgroundImageMode.ASPECT_FIT,
    }

    def __init__(
        self,
        profile_name: str | None = None,
        profile_guid: str | None = None,
        dry_run: bool = False,
    ) -> None:
        super().__init__(dry_run=dry_run)
        self.profile_name = profile_name
        self.profile_guid = profile_guid
        self._needs_reload = False
        self._applied_live = False
        self._api_lock = threading.Lock()

    def name(self) -> str:
        return "iTerm2"

    def is_installed(self) -> bool:
        return any(candidate.exists() for candidate in self.app_candidates)

    def is_running(self) -> bool:
        result = subprocess.run(
            [
                "osascript", "-e",
                'tell application "System Events" to (name of processes) contains "iTerm2"',
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0 and "true" in result.stdout.lower()

    def apply_background(self, settings: BackgroundSettings, session_id: str | None = None) -> bool:
        if settings.blur is not None:
            self.logger.debug("iTerm2 does not expose background blur for images.")
        if settings.alignment != "center":
            self.logger.debug("iTerm2 does not expose image alignment via this backend.")
        if settings.repeat:
            self.logger.debug("iTerm2 does not expose image repeat via this backend.")

        if not self.is_installed():
            raise BackendError("iTerm2 is not installed.")

        if self.dry_run:
            self.logger.info(
                "[dry-run] Would update iTerm2 profile %s/%s with image %s",
                self.profile_name,
                self.profile_guid,
                settings.image_path,
            )
            self._needs_reload = True
            return True

        image_path: str | None = None
        if settings.enabled and settings.image_path:
            resolved = Path(settings.image_path).expanduser()
            if not resolved.exists():
                raise BackendError(f"Image file does not exist: {resolved}")
            image_path = str(resolved)

        # Blur-fill: wide composite (32:9) + COVER.
        # COVER scales by height and crops the blurred sides — no distortion.
        if image_path and settings.fit == FitMode.BLUR_FILL:
            image_path = blur_fill_composite(image_path)
            settings = BackgroundSettings(
                image_path=settings.image_path,
                opacity=settings.opacity,
                fit=FitMode.COVER,
                blur=settings.blur,
                alignment=settings.alignment,
                repeat=settings.repeat,
                enabled=settings.enabled,
            )

        # 1) Python API: update session(s) immediately
        if self.is_running():
            self._apply_live(settings, image_path, session_id)

        # 2) Plist: persist for iTerm2 restart
        self._update_plist(settings, image_path)

        self._needs_reload = False
        return True

    def get_capabilities(self) -> dict[str, bool]:
        return CAPABILITY_MATRIX[TerminalType.ITERM2]

    def setup_new_window_hook(self) -> str:
        return (
            'if [ "$TERM_PROGRAM" = "iTerm.app" ] && command -v twm >/dev/null 2>&1; '
            'then (sleep 0.5 && twm random --terminal iterm2 >/dev/null 2>&1 || true) & fi'
        )

    def reload_if_needed(self) -> bool:
        if self._applied_live or not self._needs_reload:
            self._needs_reload = False
            return True
        self._needs_reload = False
        return False

    # -- Session enumeration --

    def enumerate_sessions(self) -> list[Iterm2SessionInfo]:
        """List all open iTerm2 sessions via a subprocess to avoid event loop conflicts."""
        if not self.is_running():
            return []

        script = (
            "import json, iterm2\n"
            "async def main(c):\n"
            "    app = await iterm2.async_get_app(c)\n"
            "    cur = None\n"
            "    if app.current_window and app.current_window.current_tab:\n"
            "        cur = app.current_window.current_tab.current_session.session_id\n"
            "    out = []\n"
            "    for wi, w in enumerate(app.windows):\n"
            "        for ti, t in enumerate(w.tabs):\n"
            "            for s in t.all_sessions:\n"
            "                out.append({'id': s.session_id, 'name': s.name or s.session_id,\n"
            "                            'wi': wi, 'ti': ti, 'cur': s.session_id == cur})\n"
            "    print(json.dumps(out))\n"
            "iterm2.run_until_complete(main)\n"
        )

        try:
            import sys
            result = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True, text=True, timeout=8,
            )
            if result.returncode != 0:
                self.logger.warning("Session enumeration failed: %s", result.stderr.strip())
                return []

            import json
            data = json.loads(result.stdout.strip())
            return [
                Iterm2SessionInfo(
                    session_id=item["id"],
                    session_name=item["name"],
                    window_index=item["wi"],
                    tab_index=item["ti"],
                    is_current=item["cur"],
                )
                for item in data
            ]
        except subprocess.TimeoutExpired:
            self.logger.warning("Session enumeration timed out.")
            return []
        except Exception as exc:
            self.logger.warning("Failed to enumerate sessions: %s", exc)
            return []

    # -- Python API: set background on session(s) --

    def _apply_live(self, settings: BackgroundSettings, image_path: str | None, session_id: str | None = None) -> None:
        try:
            with self._api_lock:
                self._apply_via_python_api(settings, image_path, session_id)
            self._applied_live = True
            self.logger.debug("Python API: updated iTerm2 session(s).")
        except Exception as exc:
            self.logger.warning("Python API failed (non-fatal): %s", exc)

    def _apply_via_python_api(
        self, settings: BackgroundSettings, image_path: str | None, session_id: str | None = None
    ) -> None:
        async def _inner(connection: iterm2.Connection) -> None:
            app = await iterm2.async_get_app(connection)

            # Resolve target sessions
            if session_id is None:
                sessions = [app.current_window.current_tab.current_session]
            elif session_id == "__all__":
                sessions = [s for w in app.windows for t in w.tabs for s in t.all_sessions]
            else:
                sessions = [
                    s for w in app.windows for t in w.tabs for s in t.all_sessions
                    if s.session_id == session_id
                ]

            change = iterm2.LocalWriteOnlyProfile()
            change.set_background_image_location(image_path or "")
            if settings.opacity is not None:
                change.set_blend(settings.opacity)
            fit_mode = self.PYTHON_API_FIT_MAP.get(settings.fit)
            if fit_mode is not None:
                change.set_background_image_mode(fit_mode)

            # Update live sessions
            for s in sessions:
                await s.async_set_profile_properties(change)

            # Update the profile so Cmd+T new tabs inherit the same settings.
            # PartialProfile updates propagate to ALL sessions using that profile,
            # so we save non-target sessions' backgrounds and restore them after.
            target_name = self.profile_name
            if not target_name and sessions:
                p = await sessions[0].async_get_profile()
                target_name = p.name if p else None

            if target_name:
                target_ids = {s.session_id for s in sessions}
                all_sessions = [s for w in app.windows for t in w.tabs for s in t.all_sessions]
                non_target = [s for s in all_sessions if s.session_id not in target_ids]

                # Save non-target sessions' current background settings
                saved: list[tuple] = []
                for s in non_target:
                    try:
                        prof = await s.async_get_profile()
                        saved.append((
                            s,
                            prof.background_image_location or "",
                            prof.blend,
                            prof.background_image_mode,
                        ))
                    except Exception:
                        pass

                # Update the profile (affects all sessions using it)
                fit_int = self.FIT_MODE_MAP.get(settings.fit, 0)
                all_profiles = await iterm2.PartialProfile.async_query(connection)
                for p in all_profiles:
                    if p.name == target_name:
                        await p.async_set_background_image_location(image_path or "")
                        if settings.opacity is not None:
                            await p.async_set_blend(settings.opacity)
                        await p.async_set_background_image_mode(fit_int)
                        break

                # Restore non-target sessions' original backgrounds
                for s, loc, blend, mode in saved:
                    try:
                        restore = iterm2.LocalWriteOnlyProfile()
                        restore.set_background_image_location(loc)
                        if blend is not None:
                            restore.set_blend(blend)
                        if mode is not None:
                            restore.set_background_image_mode(mode)
                        await s.async_set_profile_properties(restore)
                    except Exception:
                        pass

        iterm2.run_until_complete(_inner)

    # -- Plist: persist for iTerm2 restart --

    def _update_plist(
        self, settings: BackgroundSettings, image_path: str | None
    ) -> None:
        preferences = self._load_preferences()
        profile = self._resolve_profile(preferences)

        if image_path:
            profile["Background Image Location"] = image_path
            profile["Background Image Mode"] = self._map_fit_mode(settings.fit)
            if settings.opacity is not None:
                profile["Blend"] = float(settings.opacity)
        else:
            profile["Background Image Location"] = ""

        self._write_preferences(preferences)

    def _load_preferences(self) -> dict:
        if not self.preferences_file.exists():
            raise BackendError(
                f"iTerm2 preferences file does not exist: {self.preferences_file}"
            )
        with self.preferences_file.open("rb") as handle:
            return plistlib.load(handle)

    def _write_preferences(self, preferences: dict) -> None:
        with self.preferences_file.open("wb") as handle:
            plistlib.dump(preferences, handle, fmt=plistlib.FMT_BINARY, sort_keys=False)

        # Use 'defaults read' to force the preferences system to pick up the
        # new plist without killing cfprefsd (which causes a race condition
        # where iTerm2 may re-read stale cached values).
        subprocess.run(
            ["defaults", "read", "com.googlecode.iterm2", "New Bookmarks"],
            check=False,
            capture_output=True,
        )

    def _resolve_profile(self, preferences: dict) -> dict:
        bookmarks = preferences.get("New Bookmarks")
        if not isinstance(bookmarks, list):
            raise BackendError("iTerm2 preferences do not contain 'New Bookmarks'.")

        resolved = None
        if self.profile_guid:
            resolved = next(
                (item for item in bookmarks if item.get("Guid") == self.profile_guid),
                None,
            )
        elif self.profile_name:
            resolved = next(
                (item for item in bookmarks if item.get("Name") == self.profile_name),
                None,
            )
        else:
            default_guid = preferences.get("Default Bookmark Guid")
            resolved = next(
                (item for item in bookmarks if item.get("Guid") == default_guid),
                None,
            )

        if not isinstance(resolved, dict):
            raise BackendError(
                "Unable to resolve the target iTerm2 profile. Set profile_guid or profile in config."
            )

        return resolved

    def _map_fit_mode(self, fit_mode: FitMode) -> int:
        if fit_mode == FitMode.CENTER:
            self.logger.warning(
                "iTerm2 does not expose a dedicated center mode. Falling back to aspect fit."
            )
            return self.FIT_MODE_MAP[FitMode.CONTAIN]
        return self.FIT_MODE_MAP[fit_mode]

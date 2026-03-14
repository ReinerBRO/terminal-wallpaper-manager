from __future__ import annotations

import subprocess
from pathlib import Path

from twm.backends.base import BackendError, TerminalBackend
from twm.models import BackgroundSettings, CAPABILITY_MATRIX, FitMode, TerminalType
from twm.utils.image_processor import blur_fill_composite


MANAGED_START = "# >>> twm managed background start"
MANAGED_END = "# <<< twm managed background end"


class GhosttyBackend(TerminalBackend):
    """Ghostty backend based on managed config-file updates."""

    def __init__(self, config_path: str | None = None, dry_run: bool = False) -> None:
        super().__init__(dry_run=dry_run)
        self.config_file = self._resolve_config_file(config_path)

    def name(self) -> str:
        return "Ghostty"

    def is_installed(self) -> bool:
        return any(
            candidate.exists()
            for candidate in (
                Path("/Applications/Ghostty.app"),
                Path("~/Applications/Ghostty.app").expanduser(),
            )
        )

    def is_running(self) -> bool:
        result = subprocess.run(
            ["pgrep", "-x", "ghostty"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0

    def apply_background(self, settings: BackgroundSettings) -> bool:
        if not self.is_installed():
            raise BackendError("Ghostty is not installed.")

        # Blur-fill: wide composite (32:9) + cover to avoid distortion
        if settings.image_path and settings.fit == FitMode.BLUR_FILL:
            processed = blur_fill_composite(str(Path(settings.image_path).expanduser()))
            settings = BackgroundSettings(
                image_path=processed,
                opacity=settings.opacity,
                fit=FitMode.COVER,
                blur=settings.blur,
                alignment=settings.alignment,
                repeat=settings.repeat,
                enabled=settings.enabled,
            )

        lines = self._read_config_lines()
        managed_block = self._build_managed_block(settings)
        new_lines = self._replace_managed_block(lines, managed_block)

        if self.dry_run:
            self.logger.info(
                "[dry-run] Would update Ghostty config at %s with image %s",
                self.config_file,
                settings.image_path,
            )
            return True

        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        self.config_file.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")
        return True

    def get_capabilities(self) -> dict[str, bool]:
        return CAPABILITY_MATRIX[TerminalType.GHOSTTY]

    def setup_new_window_hook(self) -> str:
        return (
            'if [ "$TERM_PROGRAM" = "ghostty" ] && command -v twm >/dev/null 2>&1; '
            'then twm random --terminal ghostty >/dev/null 2>&1 || true; fi'
        )

    def reload_if_needed(self) -> bool:
        self.logger.debug(
            "Ghostty config was updated. Open a new window, or use Ghostty's manual reload command if your version supports it."
        )
        return False

    def _resolve_config_file(self, override: str | None) -> Path:
        if override:
            return Path(override).expanduser()

        xdg = Path("~/.config/ghostty/config").expanduser()
        macos = Path(
            "~/Library/Application Support/com.mitchellh.ghostty/config"
        ).expanduser()

        if macos.exists():
            return macos
        if xdg.exists():
            return xdg
        return xdg

    def _read_config_lines(self) -> list[str]:
        if not self.config_file.exists():
            return []
        return self.config_file.read_text(encoding="utf-8").splitlines()

    def _build_managed_block(self, settings: BackgroundSettings) -> list[str]:
        if settings.blur is not None:
            self.logger.debug("Ghostty does not support background blur.")

        fit_value, repeat_value = self._map_fit(settings)
        opacity_line = (
            f"background-image-opacity = {settings.opacity:.3f}"
            if settings.opacity is not None
            else "background-image-opacity ="
        )

        return [
            MANAGED_START,
            self._image_line(settings),
            opacity_line,
            f"background-image-fit = {fit_value}",
            f'background-image-position = "{settings.alignment}"',
            f"background-image-repeat = {str(repeat_value).lower()}",
            MANAGED_END,
        ]

    def _image_line(self, settings: BackgroundSettings) -> str:
        if not settings.enabled or not settings.image_path:
            return "background-image ="

        image_path = Path(settings.image_path).expanduser()
        if not image_path.exists():
            raise BackendError(f"Image file does not exist: {image_path}")

        escaped = str(image_path).replace("\\", "\\\\").replace('"', '\\"')
        return f'background-image = "{escaped}"'

    def _replace_managed_block(
        self,
        lines: list[str],
        managed_block: list[str],
    ) -> list[str]:
        start_index = None
        end_index = None
        for index, line in enumerate(lines):
            if line.strip() == MANAGED_START:
                start_index = index
            if line.strip() == MANAGED_END:
                end_index = index
                break

        if start_index is None or end_index is None:
            stripped = list(lines)
            if stripped and stripped[-1].strip():
                stripped.append("")
            stripped.extend(managed_block)
            return stripped

        return lines[:start_index] + managed_block + lines[end_index + 1 :]

    def _map_fit(self, settings: BackgroundSettings) -> tuple[str, bool]:
        if settings.fit == FitMode.FILL:
            return "stretch", settings.repeat
        if settings.fit == FitMode.TILE:
            return "none", True
        if settings.fit == FitMode.CENTER:
            return "none", False
        if settings.fit == FitMode.CONTAIN:
            return "contain", settings.repeat
        if settings.fit == FitMode.COVER:
            return "cover", settings.repeat
        raise BackendError(f"Unsupported Ghostty fit mode: {settings.fit}")

# terminal-wallpaper-manager

`terminal-wallpaper-manager` provides both a CLI, `twm`, and a PySide6-based macOS GUI app to manage background images for Terminal.app, iTerm2, and Ghostty. It supports one-off image changes, random selection, rotation loops, a small in-process daemon, per-terminal configuration, image gallery browsing, and environment diagnostics.

## Goals

- Keep background management consistent across multiple macOS terminals.
- Support per-terminal image pools and rotation strategies.
- Preserve terminal-specific capability differences instead of flattening them.
- Make daemonized rotation usable from both interactive shells and `launchd`.

## Support Matrix

| Terminal | Image Path | Opacity | Fit | Blur | Alignment | Repeat | Reload Behavior |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Terminal.app | Yes | No | No | No | No | No | Reapplies updated profile to running tabs via AppleScript |
| iTerm2 | Yes | Yes, approximated via profile `Blend` | Yes | No | No | No | Current session can update immediately via proprietary escape sequence; existing sessions may still need a new tab/window |
| Ghostty | Yes | Yes | Yes | No | Yes | Yes | `twm` updates config file; new windows are the safe path, and manual Ghostty reload remains user-controlled |

## Installation

### Local editable install

```bash
cd terminal-wallpaper-manager
python3 -m pip install -e .
```

### Install GUI and packaging extras

```bash
python3 -m pip install -e .[dev]
```

`PySide6` is installed as a runtime dependency. The optional `dev` extra adds `py2app` for `.app` bundle generation.

### Verify the CLI and GUI

```bash
twm --help
twm capabilities
twm doctor
twm-gui
# or run directly from the repo root
python3 twm/gui/app.py
```

## Project Layout

```text
terminal-wallpaper-manager/
  README.md
  pyproject.toml
  setup_app.py
  config.example.yaml
  launchd/
    com.twm.daemon.plist
  resources/
    icon.icns
    dmg-background.png
  scripts/
    build_dmg.sh
  twm/
    __init__.py
    cli.py
    config.py
    models.py
    scheduler.py
    randomizer.py
    capabilities.py
    doctor.py
    utils/
      __init__.py
      image_scanner.py
      logger.py
    backends/
      __init__.py
      base.py
      terminal_app.py
      iterm2_backend.py
      ghostty_backend.py
    gui/
      __init__.py
      app.py
      main_window.py
      controller.py
      dashboard.py
      terminal_settings.py
      image_gallery.py
      scheduler_page.py
      about_page.py
      widgets.py
      workers.py
```

## Configuration

The config lookup order is:

1. `--config /path/to/config.yaml`
2. `TWM_CONFIG`
3. `~/.config/twm/config.yaml`
4. `./config.yaml`

Start from `config.example.yaml`.

### Core fields

- `log_level`: standard Python logging level.
- `state_dir`: stores rotation history and cursor files.
- `history_size`: how many recent selections to remember for no-repeat logic.
- `defaults`: shared image directories and background defaults.
- `scheduler.default_interval_seconds`: fallback interval for daemon jobs.
- `terminals.<name>`: per-terminal settings for scanning, profile selection, and background options.

### Random Strategies

- `random`: unconstrained random choice.
- `no_repeat`: random choice with recent-history avoidance.
- `sequential`: deterministic cursor through the sorted image pool.
- `weighted`: weighted random choice using `weights`.

## CLI Commands

### Set a specific image

```bash
twm set ~/Pictures/Wallpapers/hero.png --terminal terminal
twm set ~/Pictures/Wallpapers/hero.png --terminal iterm2 --terminal ghostty
```

`set` can work without a config file if you pass `--terminal`.

### Pick one random image per terminal

```bash
twm random
twm random --terminal ghostty
```

### Run multiple foreground rotation cycles

```bash
twm rotate --iterations 5 --interval 600
```

### Run the daemon

```bash
twm daemon
twm --config ~/.config/twm/config.yaml daemon --terminal iterm2
```

### Validate config, inspect images, and diagnose the environment

```bash
twm validate-config
twm list-images
twm capabilities
twm doctor
```

## GUI Application

The GUI is designed as a native-feeling macOS windowed app with a sidebar layout similar to System Settings.

### Pages

- Dashboard: shows Terminal.app, iTerm2, and Ghostty status cards, current background previews, and doctor summary results.
- Terminal settings: one reusable settings page per terminal with enable toggle, image directories, preview, random strategy, and supported background controls.
- Image gallery: adaptive thumbnail grid with terminal filtering, drag-and-drop import, preview dialog, and file metadata.
- Scheduler: per-terminal interval controls, in-process daemon start or stop, and `launchd` installation management.
- About: app version, project link, and capability matrix.

### Launch the GUI

```bash
twm-gui
```

Direct module execution is also supported during development:

```bash
python3 twm/gui/app.py
```

### GUI Notes

- GUI changes auto-save back to `config.yaml`.
- Long-running actions such as image scanning, doctor checks, background application, and scheduler control are moved off the main Qt thread.
- The GUI reuses the existing `twm/backends/`, `twm/config.py`, `twm/randomizer.py`, and `twm/scheduler.py` logic instead of reimplementing backend behavior.

## Backend Implementation Notes

### Terminal.app

Implementation path:

- `twm` updates the selected Terminal profile in `~/Library/Preferences/com.apple.Terminal.plist`.
- The actual image reference is stored as `BackgroundImageBookmark`.
- After writing the profile, `twm` uses AppleScript to apply that profile to currently open tabs.

Important limitations:

- Terminal.app does not expose fine-grained image controls in the AppleScript surface used here.
- `opacity`, `fit`, `blur`, `alignment`, and `repeat` are therefore treated as unsupported and logged as warnings.
- Background changes are profile-scoped. The profile you configure should be the one you actually use for new windows.

### iTerm2

Implementation path:

- `twm` first tries the current-session proprietary escape sequence:
  - `ESC ]1337;SetBackgroundImageFile=<base64(path)> BEL`
- For persistence, `twm` also updates the selected profile in `~/Library/Preferences/com.googlecode.iterm2.plist`.
- `fit` is written through `Background Image Mode`.
- `opacity` is approximated through profile `Blend`.

Important limitations:

- The escape sequence only affects the current iTerm2 session where `twm` is running.
- Existing sessions outside the current shell may still need a new tab, new window, or manual profile reload.
- `alignment`, `repeat`, and `blur` are not exposed by this backend and generate warnings.

### Ghostty

Implementation path:

- `twm` updates the Ghostty config file directly.
- It writes a small managed block with:
  - `background-image`
  - `background-image-opacity`
  - `background-image-fit`
  - `background-image-position`
  - `background-image-repeat`
- If both the macOS-specific config path and XDG config exist, `twm` prefers the macOS-specific path because it overrides earlier config files.

Important limitations:

- `twm` does not automate Ghostty reload. Safe behavior is: update config, then open a new window.
- `fill` is mapped to Ghostty `stretch`.
- `tile` is approximated with `background-image-fit = none` plus `background-image-repeat = true`.
- `blur` is unsupported and logged as a warning.

## Shell Hook Snippets

Each backend exposes a shell-hook string intended for `~/.zshrc` or a similar shell startup file. The current built-in patterns are:

```bash
if [ "$TERM_PROGRAM" = "Apple_Terminal" ] && command -v twm >/dev/null 2>&1; then
  twm random --terminal terminal >/dev/null 2>&1 || true
fi

if [ "$TERM_PROGRAM" = "iTerm.app" ] && command -v twm >/dev/null 2>&1; then
  twm random --terminal iterm2 >/dev/null 2>&1 || true
fi

if [ "$TERM_PROGRAM" = "ghostty" ] && command -v twm >/dev/null 2>&1; then
  twm random --terminal ghostty >/dev/null 2>&1 || true
fi
```

Use these carefully. They run whenever a shell starts, so they are best paired with explicit terminal filters and stable configs.

## Daemon Mode

The daemon is intentionally small:

- It runs inside the `twm` process.
- Each terminal gets its own `threading.Timer` job.
- Rotation state is persisted under `state_dir`.
- `no_repeat` and `sequential` survive restarts because state is written to disk.

This is suitable for `launchd` or a long-lived shell session.

## launchd Integration

The repository includes `launchd/com.twm.daemon.plist` as a starting point.

Typical flow:

```bash
mkdir -p ~/Library/LaunchAgents
cp launchd/com.twm.daemon.plist ~/Library/LaunchAgents/
launchctl unload ~/Library/LaunchAgents/com.twm.daemon.plist 2>/dev/null || true
launchctl load ~/Library/LaunchAgents/com.twm.daemon.plist
```

Before loading it:

- Replace `/Users/YOUR_USER/.config/twm/config.yaml` with your actual path.
- Ensure `twm` is available on the `PATH` used by `launchd`.
- If you installed into a virtual environment, prefer a wrapper script or an absolute interpreter path.

The GUI scheduler page can install or uninstall a per-user LaunchAgent for the same daemon workflow.

## Packaging A macOS App And DMG

### Build the `.app` bundle

```bash
python3 -m pip install -e .[dev]
python3 setup_app.py py2app
```

This creates `dist/Terminal Wallpaper Manager.app`.

### Build the DMG

```bash
./scripts/build_dmg.sh
```

The script:

- builds the `.app` bundle with `py2app`
- stages an `Applications` shortcut
- prefers `create-dmg` for a polished drag-and-drop installer
- falls back to `hdiutil` if `create-dmg` is unavailable
- uses `resources/icon.icns` and `resources/dmg-background.png` when present

If you want the polished DMG layout path, install `create-dmg` first:

```bash
brew install create-dmg
```

## Known Limitations

- This project is macOS-only.
- Terminal.app background changes are profile-scoped, not per-tab image settings with fine-grained controls.
- iTerm2 live updates are strongest when `twm` runs inside the target iTerm2 session.
- Ghostty support is config-file oriented; `twm` intentionally avoids fake hot-reload promises.
- Weighted rotation is per-path. If paths change, update the weights in config.
- Only `jpg`, `jpeg`, `png`, `webp`, and `gif` are scanned by default.

## Troubleshooting

### `twm doctor` reports missing AppleScript or Swift

- `osascript` is required for Terminal.app refresh actions.
- `swift` is required to generate the bookmark data Terminal.app stores for background images.
- Install Xcode Command Line Tools if Swift is missing:

```bash
xcode-select --install
```

### Terminal.app image changes do not show up

- Confirm the configured `profile` exists in Terminal.app.
- Confirm that profile is the one used by your windows.
- Re-run `twm doctor`.
- Open a fresh Terminal window after changing the image.

### iTerm2 keeps the old image in existing tabs

- Run `twm` from inside the target iTerm2 session if you want the escape sequence to apply immediately.
- Otherwise open a new tab/window that uses the updated profile.

### Ghostty still shows the old background

- Open a new Ghostty window.
- Check whether you have both `~/.config/ghostty/config` and `~/Library/Application Support/com.mitchellh.ghostty/config`; the latter may override the former.
- Inspect the managed block appended by `twm`.

## Notes On Realism

The backends intentionally do not pretend these terminals share the same API surface. `twm` encodes the mismatch directly:

- Terminal.app is the most constrained and profile-oriented.
- iTerm2 is the most flexible for session-local updates.
- Ghostty is the cleanest config-file target but remains conservative about reload behavior in this tool.

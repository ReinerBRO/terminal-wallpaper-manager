from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from twm.models import (
    AppConfig,
    BackgroundSettings,
    FitMode,
    RandomStrategy,
    SchedulerSettings,
    TerminalConfig,
    TerminalType,
)


DEFAULT_CONFIG_LOCATIONS = (
    Path("~/.config/twm/config.yaml").expanduser(),
    Path.cwd() / "config.yaml",
)
DEFAULT_STATE_DIR = Path("~/Library/Application Support/twm").expanduser()


class ConfigError(RuntimeError):
    """Raised when configuration cannot be loaded or validated."""


def resolve_output_config_path(cli_path: str | Path | None = None) -> Path:
    """Resolve the best destination path for saving configuration."""

    if cli_path:
        return Path(cli_path).expanduser()

    env_path = _expand_optional_path(os.environ.get("TWM_CONFIG"))
    if env_path is not None:
        return env_path

    for candidate in DEFAULT_CONFIG_LOCATIONS:
        if candidate.exists():
            return candidate

    return DEFAULT_CONFIG_LOCATIONS[0]


def resolve_config_path(cli_path: str | Path | None) -> Path:
    """Resolve the configuration path according to the documented priority."""

    if cli_path:
        candidate = Path(cli_path).expanduser()
        if not candidate.exists():
            raise ConfigError(f"Config file does not exist: {candidate}")
        return candidate

    env_path = _expand_optional_path(os.environ.get("TWM_CONFIG"))
    if env_path and env_path.exists():
        return env_path
    if env_path and not env_path.exists():
        raise ConfigError(f"TWM_CONFIG points to a missing file: {env_path}")

    for candidate in DEFAULT_CONFIG_LOCATIONS:
        if candidate.exists():
            return candidate

    searched = ", ".join(str(item) for item in DEFAULT_CONFIG_LOCATIONS)
    raise ConfigError(
        "No configuration file found. Checked TWM_CONFIG, "
        f"{searched}, and any --config value."
    )


def load_config(
    cli_path: str | Path | None = None,
    *,
    require_exists: bool = True,
) -> AppConfig:
    """Load and validate the YAML configuration file."""

    config_path: Path | None = None
    if require_exists:
        config_path = resolve_config_path(cli_path)
    else:
        try:
            config_path = resolve_config_path(cli_path)
        except ConfigError:
            if cli_path or os.environ.get("TWM_CONFIG"):
                raise
            return AppConfig(source_path=None, state_dir=DEFAULT_STATE_DIR)

    raw = _load_yaml(config_path)
    config = _parse_app_config(raw, config_path)
    validate_config(config)
    return config


def save_config(
    config: AppConfig,
    path: str | Path | None = None,
) -> Path:
    """Serialize and persist a validated configuration file."""

    validate_config(config)
    destination = resolve_output_config_path(path or config.source_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with destination.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(
            _serialize_app_config(config),
            handle,
            allow_unicode=False,
            sort_keys=False,
        )

    return destination


def validate_config(config: AppConfig) -> None:
    """Validate semantic correctness of the parsed configuration."""

    if config.history_size <= 0:
        raise ConfigError("history_size must be greater than 0.")

    if config.scheduler.default_interval_seconds <= 0:
        raise ConfigError("scheduler.default_interval_seconds must be greater than 0.")

    for terminal in config.terminals:
        if terminal.interval_seconds is not None and terminal.interval_seconds <= 0:
            raise ConfigError(
                f"{terminal.terminal.value}.interval_seconds must be greater than 0."
            )

        if terminal.background.opacity is not None and not 0 <= terminal.background.opacity <= 1:
            raise ConfigError(
                f"{terminal.terminal.value}.background.opacity must be between 0 and 1."
            )

        if terminal.background.blur is not None and terminal.background.blur < 0:
            raise ConfigError(
                f"{terminal.terminal.value}.background.blur must be >= 0."
            )

        for _, weight in terminal.weights:
            if weight <= 0:
                raise ConfigError(
                    f"{terminal.terminal.value}.weights values must be greater than 0."
                )


def build_default_terminal_config(terminal: TerminalType) -> TerminalConfig:
    """Create a minimal in-memory config for one-off commands."""

    return TerminalConfig(
        terminal=terminal,
        enabled=True,
        profile="Basic" if terminal == TerminalType.TERMINAL else None,
    )


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    if not isinstance(data, dict):
        raise ConfigError(f"Config root must be a mapping: {path}")

    return data


def _parse_app_config(raw: dict[str, Any], source_path: Path) -> AppConfig:
    defaults = _mapping(raw.get("defaults"), field_name="defaults")
    scheduler_raw = _mapping(raw.get("scheduler"), field_name="scheduler")
    terminals_raw = _mapping(raw.get("terminals"), field_name="terminals")

    default_background = _parse_background(
        _mapping(defaults.get("background"), field_name="defaults.background")
    )

    scheduler = SchedulerSettings(
        enabled=bool(scheduler_raw.get("enabled", False)),
        default_interval_seconds=int(
            scheduler_raw.get("default_interval_seconds", 1800)
        ),
        startup_delay_seconds=int(scheduler_raw.get("startup_delay_seconds", 0)),
    )

    terminal_items: list[TerminalConfig] = []
    for terminal_type in TerminalType:
        raw_item = _mapping(terminals_raw.get(terminal_type.value))
        if not raw_item:
            continue

        background_defaults = BackgroundSettings(
            image_path=None,
            opacity=default_background.opacity,
            fit=default_background.fit,
            blur=default_background.blur,
            alignment=default_background.alignment,
            repeat=default_background.repeat,
            enabled=default_background.enabled,
        )

        background = _parse_background(
            _mapping(raw_item.get("background")),
            defaults=background_defaults,
        )

        item = TerminalConfig(
            terminal=terminal_type,
            enabled=bool(raw_item.get("enabled", True)),
            images=_tuple_of_strings(raw_item.get("images", defaults.get("images", ()))),
            recursive=bool(raw_item.get("recursive", defaults.get("recursive", True))),
            strategy=_enum_value(
                RandomStrategy,
                raw_item.get("strategy", defaults.get("strategy", "no_repeat")),
                field_name=f"terminals.{terminal_type.value}.strategy",
            ),
            interval_seconds=_optional_int(raw_item.get("interval_seconds")),
            profile=_optional_string(raw_item.get("profile")),
            profile_guid=_optional_string(raw_item.get("profile_guid")),
            config_path=_optional_string(raw_item.get("config_path")),
            weights=_parse_weights(_mapping(raw_item.get("weights"))),
            background=background,
        )
        terminal_items.append(item)

    state_dir = Path(raw.get("state_dir", DEFAULT_STATE_DIR)).expanduser()
    history_size = int(raw.get("history_size", 50))
    log_level = str(raw.get("log_level", "INFO"))

    return AppConfig(
        source_path=source_path,
        state_dir=state_dir,
        history_size=history_size,
        log_level=log_level,
        scheduler=scheduler,
        terminals=tuple(terminal_items),
    )


def _parse_background(
    raw: dict[str, Any] | None,
    *,
    defaults: BackgroundSettings | None = None,
) -> BackgroundSettings:
    active_defaults = defaults or BackgroundSettings(image_path=None)
    item = raw or {}

    opacity = item.get("opacity", active_defaults.opacity)
    blur = item.get("blur", active_defaults.blur)

    return BackgroundSettings(
        image_path=_optional_string(item.get("image_path", active_defaults.image_path)),
        opacity=None if opacity is None else float(opacity),
        fit=_enum_value(
            FitMode,
            item.get("fit", active_defaults.fit.value),
            field_name="background.fit",
        ),
        blur=None if blur is None else float(blur),
        alignment=str(item.get("alignment", active_defaults.alignment)),
        repeat=bool(item.get("repeat", active_defaults.repeat)),
        enabled=bool(item.get("enabled", active_defaults.enabled)),
    )


def _serialize_app_config(config: AppConfig) -> dict[str, Any]:
    return {
        "log_level": config.log_level,
        "state_dir": str(config.state_dir),
        "history_size": config.history_size,
        "scheduler": {
            "enabled": config.scheduler.enabled,
            "default_interval_seconds": config.scheduler.default_interval_seconds,
            "startup_delay_seconds": config.scheduler.startup_delay_seconds,
        },
        "terminals": {
            terminal.terminal.value: _serialize_terminal_config(terminal)
            for terminal in config.terminals
        },
    }


def _serialize_terminal_config(config: TerminalConfig) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "enabled": config.enabled,
        "images": list(config.images),
        "recursive": config.recursive,
        "strategy": config.strategy.value,
        "background": _serialize_background(config.background),
    }

    if config.interval_seconds is not None:
        payload["interval_seconds"] = config.interval_seconds
    if config.profile is not None:
        payload["profile"] = config.profile
    if config.profile_guid is not None:
        payload["profile_guid"] = config.profile_guid
    if config.config_path is not None:
        payload["config_path"] = config.config_path
    if config.weights:
        payload["weights"] = {path: weight for path, weight in config.weights}

    return payload


def _serialize_background(background: BackgroundSettings) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "fit": background.fit.value,
        "alignment": background.alignment,
        "repeat": background.repeat,
        "enabled": background.enabled,
    }

    if background.image_path is not None:
        payload["image_path"] = background.image_path
    if background.opacity is not None:
        payload["opacity"] = background.opacity
    if background.blur is not None:
        payload["blur"] = background.blur

    return payload


def _parse_weights(raw: dict[str, Any]) -> tuple[tuple[str, float], ...]:
    return tuple((str(Path(key).expanduser()), float(value)) for key, value in raw.items())


def _mapping(value: Any, *, field_name: str | None = None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        name = field_name or "mapping"
        raise ConfigError(f"{name} must be a mapping.")
    return value


def _tuple_of_strings(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if not isinstance(value, list):
        raise ConfigError("Expected a string or list of strings for image paths.")
    return tuple(str(item) for item in value)


def _enum_value(enum_type: type[RandomStrategy] | type[FitMode], value: Any, *, field_name: str) -> Any:
    try:
        return enum_type(str(value))
    except ValueError as exc:
        valid = ", ".join(item.value for item in enum_type)
        raise ConfigError(f"{field_name} must be one of: {valid}") from exc


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _expand_optional_path(value: str | None) -> Path | None:
    if value is None:
        return None
    return Path(value).expanduser()

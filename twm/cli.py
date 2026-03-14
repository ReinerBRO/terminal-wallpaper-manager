from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from twm.backends import create_backend
from twm.backends.base import BackendError
from twm.capabilities import build_capability_table
from twm.config import ConfigError, build_default_terminal_config, load_config
from twm.doctor import run_doctor
from twm.models import AppConfig, BackgroundSettings, FitMode, TerminalConfig, TerminalType
from twm.preference import PreferenceError, current_image, dislike_image, like_image
from twm.randomizer import ImagePool, RandomizerError
from twm.scheduler import RotationJob, WallpaperDaemon
from twm.utils.logger import setup_logging


console = Console()


@dataclass
class CliContext:
    config_path: str | None
    dry_run: bool


TERMINAL_CHOICE = click.Choice([item.value for item in TerminalType], case_sensitive=False)
FIT_CHOICE = click.Choice([item.value for item in FitMode], case_sensitive=False)


def terminal_option(function):
    return click.option(
        "--terminal",
        "terminal_names",
        multiple=True,
        type=TERMINAL_CHOICE,
        help="Limit the command to one or more terminals.",
    )(function)


def fit_option(function):
    return click.option(
        "--fit",
        "fit_mode",
        type=FIT_CHOICE,
        default=None,
        help="Override fit mode (contain, cover, fill, tile, center, blur_fill).",
    )(function)


def opacity_option(function):
    return click.option(
        "--opa", "--opacity",
        "opacity",
        type=click.FloatRange(min=0.0, max=1.0),
        default=None,
        help="Override opacity (0.0 ~ 1.0).",
    )(function)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--dry-run", is_flag=True, help="Print actions without changing files.")
@click.pass_context
def main(ctx: click.Context, config_path: Path | None, dry_run: bool) -> None:
    """terminal-wallpaper-manager CLI."""

    setup_logging("INFO")
    ctx.obj = CliContext(
        config_path=str(config_path) if config_path is not None else None,
        dry_run=dry_run,
    )


@main.command()
@click.argument("image", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@terminal_option
@fit_option
@opacity_option
@click.pass_obj
def set(context: CliContext, image: Path, terminal_names: tuple[str, ...], fit_mode: str | None, opacity: float | None) -> None:
    """Apply one explicit image to the selected terminal backends."""

    config = _load_or_empty_config(context)
    targets = _resolve_targets(
        config,
        terminal_names,
        allow_transient=True,
        require_config=False,
    )
    targets = _override_background(targets, fit=FitMode(fit_mode) if fit_mode else None, opacity=opacity)
    _apply_image_to_targets(
        config,
        targets,
        image=image,
        dry_run=context.dry_run,
        force_enable=True,
    )


@main.command()
@terminal_option
@fit_option
@opacity_option
@click.option(
    "--scope",
    type=click.Choice(["current", "all"], case_sensitive=False),
    default="current",
    show_default=True,
    help="Apply to current session only or all sessions.",
)
@click.pass_obj
def random(context: CliContext, terminal_names: tuple[str, ...], fit_mode: str | None, opacity: float | None, scope: str) -> None:
    """Pick and apply one random image per selected terminal."""

    config = _load_required_config(context)
    targets = _resolve_targets(config, terminal_names, allow_transient=False)
    targets = _override_background(targets, fit=FitMode(fit_mode) if fit_mode else None, opacity=opacity)
    session_id = "__all__" if scope == "all" else None
    _rotate_once(config, targets, dry_run=context.dry_run, session_id=session_id)


@main.command()
@terminal_option
@fit_option
@opacity_option
@click.option(
    "--iterations",
    default=1,
    show_default=True,
    type=click.IntRange(min=1),
    help="Number of rotation cycles to run.",
)
@click.option(
    "--interval",
    "interval_override",
    type=click.IntRange(min=1),
    help="Sleep between cycles in seconds.",
)
@click.pass_obj
def rotate(
    context: CliContext,
    terminal_names: tuple[str, ...],
    fit_mode: str | None,
    opacity: float | None,
    iterations: int,
    interval_override: int | None,
) -> None:
    """Run repeated foreground rotations."""

    config = _load_required_config(context)
    targets = _resolve_targets(config, terminal_names, allow_transient=False)
    targets = _override_background(targets, fit=FitMode(fit_mode) if fit_mode else None, opacity=opacity)

    for index in range(iterations):
        _rotate_once(config, targets, dry_run=context.dry_run)
        if index == iterations - 1:
            continue
        wait_seconds = interval_override or min(
            item.effective_interval(config.scheduler) for item in targets
        )
        logging.getLogger("twm.rotate").info(
            "Sleeping for %ss before the next cycle.", wait_seconds
        )
        time.sleep(wait_seconds)


@main.command()
@terminal_option
@click.pass_obj
def daemon(context: CliContext, terminal_names: tuple[str, ...]) -> None:
    """Run the in-process wallpaper rotation daemon."""

    config = _load_required_config(context)
    targets = _resolve_targets(config, terminal_names, allow_transient=False)

    jobs: list[RotationJob] = []
    for target in targets:
        callback = _make_rotation_callback(config, target, context.dry_run)
        jobs.append(
            RotationJob(
                name=target.terminal.value,
                interval_seconds=target.effective_interval(config.scheduler),
                callback=callback,
                initial_delay_seconds=config.scheduler.startup_delay_seconds,
            )
        )

    WallpaperDaemon(jobs).start()


@main.command("validate-config")
@click.pass_obj
def validate_config_command(context: CliContext) -> None:
    """Validate the configuration file and print a compact summary."""

    config = _load_required_config(context)
    table = Table(title="Configuration Summary")
    table.add_column("Terminal", style="bold")
    table.add_column("Enabled")
    table.add_column("Images")
    table.add_column("Strategy")
    table.add_column("Interval (s)")

    for terminal_config in config.terminals:
        table.add_row(
            terminal_config.terminal.value,
            str(terminal_config.enabled).lower(),
            str(len(terminal_config.images)),
            terminal_config.strategy.value,
            str(terminal_config.effective_interval(config.scheduler)),
        )

    console.print(
        f"Configuration valid: {config.source_path if config.source_path else 'in-memory'}"
    )
    console.print(table)


@main.command("list-images")
@terminal_option
@click.pass_obj
def list_images(context: CliContext, terminal_names: tuple[str, ...]) -> None:
    """List discovered images for each selected terminal."""

    config = _load_required_config(context)
    targets = _resolve_targets(config, terminal_names, allow_transient=False)

    table = Table(title="Discovered Images")
    table.add_column("Terminal", style="bold")
    table.add_column("Image")

    for target in targets:
        pool = ImagePool.from_terminal_config(
            target,
            state_dir=config.state_dir / "history",
            history_size=config.history_size,
        )
        for image in pool.as_list():
            table.add_row(target.terminal.value, str(image))

    console.print(table)


@main.command()
@terminal_option
def capabilities(terminal_names: tuple[str, ...]) -> None:
    """Print the backend capability matrix."""

    selected = tuple(TerminalType(item) for item in terminal_names) if terminal_names else None
    console.print(build_capability_table(selected))


@main.command()
@click.pass_obj
def tui(context: CliContext) -> None:
    """Launch the interactive terminal UI."""
    import logging as _logging

    from twm.tui.app import TwmApp
    from twm.tui.controller import TuiController

    # TUI mode: suppress all log output — Textual owns the terminal,
    # stray log lines (especially PIL DEBUG) corrupt the rendering.
    _logging.disable(_logging.WARNING)

    controller = TuiController(config_path=context.config_path, setup_log=False)
    TwmApp(controller=controller).run()


@main.command()
@terminal_option
@click.pass_obj
def doctor(context: CliContext, terminal_names: tuple[str, ...]) -> None:
    """Run environment and configuration checks."""

    config = _load_or_empty_config(context)
    selected = tuple(TerminalType(item) for item in terminal_names) if terminal_names else None
    checks = run_doctor(
        config if config.source_path is not None else None,
        selected_terminals=selected,
    )

    table = Table(title="Doctor Report")
    table.add_column("Category", style="bold")
    table.add_column("Target")
    table.add_column("Status")
    table.add_column("Message")
    table.add_column("Hint")

    failures = 0
    for check in checks:
        status = "ok" if check.ok else "warn"
        if not check.ok:
            failures += 1
        table.add_row(
            check.category,
            check.target,
            status,
            check.message,
            check.hint or "",
        )

    console.print(table)
    if failures:
        raise click.ClickException("Doctor reported warnings.")


@main.command()
@click.option(
    "--terminal",
    "terminal_name",
    type=TERMINAL_CHOICE,
    help="Specify which terminal's current image to like.",
)
@click.pass_obj
def like(context: CliContext, terminal_name: str | None) -> None:
    """Like the current background and save it to favorites."""

    config = _load_or_empty_config(context)
    try:
        image_path = current_image(config, terminal_name)
    except PreferenceError as exc:
        raise click.ClickException(str(exc)) from exc

    try:
        dest = like_image(config, image_path)
    except PreferenceError as exc:
        raise click.ClickException(str(exc)) from exc

    if dest is None:
        console.print(f"[yellow]Already liked:[/yellow] {image_path}")
    else:
        console.print(f"[green]Liked![/green] Saved to {dest}")


@main.command()
@click.option(
    "--terminal",
    "terminal_name",
    type=TERMINAL_CHOICE,
    help="Specify which terminal's current image to dislike.",
)
@click.pass_obj
def dislike(context: CliContext, terminal_name: str | None) -> None:
    """Dislike the current background so it won't be loaded again."""

    config = _load_or_empty_config(context)
    try:
        image_path = current_image(config, terminal_name)
    except PreferenceError as exc:
        raise click.ClickException(str(exc)) from exc

    try:
        dislike_image(config, image_path)
    except PreferenceError as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[red]Disliked![/red] {image_path} will be excluded from future rotations.")
    console.print("Run [bold]twm random[/bold] to apply a new image.")


def _load_required_config(context: CliContext) -> AppConfig:
    try:
        config = load_config(context.config_path, require_exists=True)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    setup_logging(config.log_level)
    return config


def _load_or_empty_config(context: CliContext) -> AppConfig:
    try:
        config = load_config(context.config_path, require_exists=False)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    setup_logging(config.log_level)
    return config


def _resolve_targets(
    config: AppConfig,
    terminal_names: tuple[str, ...],
    *,
    allow_transient: bool,
    require_config: bool = True,
) -> tuple[TerminalConfig, ...]:
    if terminal_names:
        targets: list[TerminalConfig] = []
        for terminal_name in terminal_names:
            terminal = TerminalType(terminal_name)
            terminal_config = config.get_terminal(terminal)
            if terminal_config is None:
                if allow_transient:
                    targets.append(build_default_terminal_config(terminal))
                    continue
                raise click.ClickException(
                    f"Terminal '{terminal.value}' is not configured."
                )
            targets.append(terminal_config)
        return tuple(targets)

    if config.terminals:
        enabled = config.enabled_terminals()
        if enabled:
            return enabled
        raise click.ClickException("No terminals are enabled in config.")

    if require_config:
        raise click.ClickException(
            "No configured terminals found. Add a config file or pass --terminal for one-off set commands."
        )
    raise click.ClickException(
        "--terminal is required when no configuration file is available."
    )


def _apply_image_to_targets(
    config: AppConfig,
    targets: tuple[TerminalConfig, ...],
    *,
    image: Path,
    dry_run: bool,
    force_enable: bool = False,
) -> None:
    results = []
    failures: list[str] = []

    for target in targets:
        settings = target.build_settings(image)
        if force_enable:
            settings = replace(settings, enabled=True)

        try:
            backend = create_backend(target, dry_run=dry_run)
            backend.apply_background(settings)
            reloaded = backend.reload_if_needed()
            results.append((target.terminal.value, str(image), backend.name(), reloaded))
        except (BackendError, OSError) as exc:
            failures.append(f"{target.terminal.value}: {exc}")

    _print_apply_summary(results)
    if failures:
        for failure in failures:
            console.print(f"[red]{failure}[/red]")
        raise click.ClickException(f"{len(failures)} terminal(s) failed.")


def _override_background(
    targets: tuple[TerminalConfig, ...],
    fit: FitMode | None = None,
    opacity: float | None = None,
) -> tuple[TerminalConfig, ...]:
    """Return a copy of *targets* with background overrides applied."""
    overrides: dict = {}
    if fit is not None:
        overrides["fit"] = fit
    if opacity is not None:
        overrides["opacity"] = opacity
    if not overrides:
        return targets
    return tuple(
        replace(t, background=replace(t.background, **overrides))
        for t in targets
    )


def _rotate_once(
    config: AppConfig,
    targets: tuple[TerminalConfig, ...],
    *,
    dry_run: bool,
    session_id: str | None = None,
) -> None:
    failures: list[str] = []
    results = []

    for target in targets:
        if not target.background.enabled:
            logging.getLogger("twm.rotate").info(
                "Skipping %s because background.enabled=false.",
                target.terminal.value,
            )
            continue

        pool = ImagePool.from_terminal_config(
            target,
            state_dir=config.state_dir / "history",
            history_size=config.history_size,
        )
        try:
            image = pool.select(target.strategy)
            backend = create_backend(target, dry_run=dry_run)
            if target.terminal == TerminalType.ITERM2 and session_id is not None:
                backend.apply_background(target.build_settings(image), session_id=session_id)
            else:
                backend.apply_background(target.build_settings(image))
            reloaded = backend.reload_if_needed()
            results.append((target.terminal.value, str(image), backend.name(), reloaded))
        except (BackendError, RandomizerError, OSError) as exc:
            failures.append(f"{target.terminal.value}: {exc}")

    _print_apply_summary(results)
    if failures:
        for failure in failures:
            console.print(f"[red]{failure}[/red]")
        raise click.ClickException(f"{len(failures)} terminal(s) failed.")


def _make_rotation_callback(
    config: AppConfig,
    target: TerminalConfig,
    dry_run: bool,
):
    def _callback() -> None:
        _rotate_once(config, (target,), dry_run=dry_run)

    return _callback


def _print_apply_summary(
    rows: list[tuple[str, str, str, bool]],
) -> None:
    if not rows:
        console.print("No changes were applied.")
        return

    table = Table(title="Apply Summary")
    table.add_column("Terminal", style="bold")
    table.add_column("Backend")
    table.add_column("Image")
    table.add_column("Reloaded")

    for terminal, image, backend_name, reloaded in rows:
        table.add_row(terminal, backend_name, image, str(reloaded).lower())

    console.print(table)


if __name__ == "__main__":
    main()

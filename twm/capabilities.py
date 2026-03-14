from __future__ import annotations

from collections.abc import Iterable

from rich.table import Table

from twm.models import CAPABILITY_MATRIX, TerminalType


def get_capabilities_for_terminal(terminal: TerminalType) -> dict[str, bool]:
    return CAPABILITY_MATRIX[terminal]


def build_capability_table(
    terminals: Iterable[TerminalType] | None = None,
) -> Table:
    table = Table(title="Terminal Capability Matrix")
    table.add_column("Terminal", style="bold")
    table.add_column("Image")
    table.add_column("Opacity")
    table.add_column("Fit")
    table.add_column("Blur")
    table.add_column("Alignment")
    table.add_column("Repeat")
    table.add_column("Reload")

    selected = tuple(terminals or TerminalType)
    for terminal in selected:
        capability = CAPABILITY_MATRIX[terminal]
        table.add_row(
            terminal.value,
            _indicator(capability["image_path"]),
            _indicator(capability["opacity"]),
            _indicator(capability["fit"]),
            _indicator(capability["blur"]),
            _indicator(capability["alignment"]),
            _indicator(capability["repeat"]),
            _indicator(capability["reload"]),
        )

    return table


def _indicator(value: bool) -> str:
    return "yes" if value else "no"

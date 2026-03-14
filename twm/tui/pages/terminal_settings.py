from __future__ import annotations

from dataclasses import replace

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import (
    Button,
    Input,
    Label,
    Select,
    Static,
    Switch,
)

from twm.models import (
    CAPABILITY_MATRIX,
    FitMode,
    RandomStrategy,
    TerminalType,
)
from twm.tui.controller import TERMINAL_LABELS, TuiController

_STRATEGY_LABELS = {
    RandomStrategy.RANDOM: "随机",
    RandomStrategy.NO_REPEAT: "不重复",
    RandomStrategy.SEQUENTIAL: "顺序",
    RandomStrategy.WEIGHTED: "加权",
}

_POOL_SOURCE_OPTIONS = [
    ("配置目录", "config"),
    ("收藏夹 (liked)", "favorites"),
    ("全部", "all"),
]


class TerminalSettingsPane(Static):
    """Terminal settings — Claude aesthetic."""

    def __init__(
        self, terminal: TerminalType, controller: TuiController, **kwargs
    ) -> None:
        super().__init__(**kwargs)
        self._terminal = terminal
        self._controller = controller
        self._caps = CAPABILITY_MATRIX[terminal]
        self._prefix = f"ts-{terminal.value}"

    def _wid(self, name: str) -> str:
        """Return a terminal-scoped widget ID."""
        return f"{self._prefix}-{name}"

    def compose(self) -> ComposeResult:
        tc = self._controller.terminal_config(self._terminal)
        label = TERMINAL_LABELS[self._terminal]

        yield Label(f"{label} 设置", classes="page-title")
        with VerticalScroll(id=self._wid("scroll")):
            with Vertical(classes="field-row"):
                yield Label("启用轮换")
                yield Switch(value=tc.enabled, id=self._wid("enabled"))

            with Vertical(classes="field-row"):
                yield Label("图片目录 (逗号分隔)")
                yield Input(
                    value=", ".join(tc.images),
                    placeholder="~/Pictures/Wallpapers/...",
                    id=self._wid("images"),
                )

            with Vertical(classes="field-row"):
                yield Label("递归扫描子目录")
                yield Switch(value=tc.recursive, id=self._wid("recursive"))

            with Vertical(classes="field-row"):
                yield Label("随机策略")
                yield Select(
                    options=[(_STRATEGY_LABELS[s], s) for s in RandomStrategy],
                    value=tc.strategy,
                    id=self._wid("strategy"),
                )

            with Vertical(classes="field-row"):
                yield Label("轮换间隔 (秒)")
                yield Input(
                    value=str(tc.interval_seconds or ""),
                    placeholder="留空则使用全局默认",
                    id=self._wid("interval"),
                )

            with Vertical(classes="field-row"):
                yield Label("Profile 名称")
                yield Input(
                    value=tc.profile or "",
                    placeholder="Default",
                    id=self._wid("profile"),
                )

            yield Label("背景参数", classes="section-title")

            if self._caps.get("opacity"):
                with Vertical(classes="field-row"):
                    yield Label("不透明度 (0.0 ~ 1.0)")
                    yield Input(
                        value=str(tc.background.opacity or 1.0),
                        id=self._wid("opacity"),
                    )

            if self._caps.get("fit"):
                with Vertical(classes="field-row"):
                    yield Label("适配模式")
                    yield Select(
                        options=[(f.value, f) for f in FitMode],
                        value=tc.background.fit,
                        id=self._wid("fit"),
                    )

            if self._caps.get("alignment"):
                with Vertical(classes="field-row"):
                    yield Label("对齐方式")
                    yield Input(
                        value=tc.background.alignment,
                        placeholder="center",
                        id=self._wid("alignment"),
                    )

            if self._caps.get("repeat"):
                with Vertical(classes="field-row"):
                    yield Label("平铺重复")
                    yield Switch(value=tc.background.repeat, id=self._wid("repeat"))

            with Vertical(classes="field-row"):
                yield Button("保存", variant="primary", id=self._wid("save"))
                yield Label("随机来源")
                yield Select(
                    options=_POOL_SOURCE_OPTIONS,
                    value="config",
                    id=self._wid("pool-source"),
                )
                yield Label("应用范围")
                yield Select(
                    options=[("当前窗口", "current"), ("所有窗口", "all")],
                    value="current",
                    id=self._wid("scope"),
                )
                yield Button("随机切换壁纸", id=self._wid("randomize"))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid == self._wid("save"):
            self._save_settings()
        elif bid == self._wid("randomize"):
            self._do_randomize()

    def _save_settings(self) -> None:
        tc = self._controller.terminal_config(self._terminal)
        w = self._wid

        enabled = self.query_one(f"#{w('enabled')}", Switch).value
        images_raw = self.query_one(f"#{w('images')}", Input).value
        images = tuple(s.strip() for s in images_raw.split(",") if s.strip())
        recursive = self.query_one(f"#{w('recursive')}", Switch).value

        strategy_val = self.query_one(f"#{w('strategy')}", Select).value
        strategy = strategy_val if isinstance(strategy_val, RandomStrategy) else tc.strategy

        interval_raw = self.query_one(f"#{w('interval')}", Input).value.strip()
        interval = int(interval_raw) if interval_raw.isdigit() else None
        profile = self.query_one(f"#{w('profile')}", Input).value.strip() or None

        bg_kwargs: dict = {}
        if self._caps.get("opacity"):
            try:
                bg_kwargs["opacity"] = float(
                    self.query_one(f"#{w('opacity')}", Input).value
                )
            except ValueError:
                pass
        if self._caps.get("fit"):
            fit_val = self.query_one(f"#{w('fit')}", Select).value
            if isinstance(fit_val, FitMode):
                bg_kwargs["fit"] = fit_val
        if self._caps.get("alignment"):
            bg_kwargs["alignment"] = (
                self.query_one(f"#{w('alignment')}", Input).value.strip() or "center"
            )
        if self._caps.get("repeat"):
            bg_kwargs["repeat"] = self.query_one(f"#{w('repeat')}", Switch).value

        new_bg = replace(tc.background, **bg_kwargs)
        new_tc = replace(
            tc,
            enabled=enabled,
            images=images,
            recursive=recursive,
            strategy=strategy,
            interval_seconds=interval,
            profile=profile,
            background=new_bg,
        )
        self._controller.replace_terminal_config(self._terminal, new_tc)
        self.notify("设置已保存")

    @work(thread=True)
    def _do_randomize(self) -> None:
        try:
            pool_source_val = self.query_one(
                f"#{self._wid('pool-source')}", Select
            ).value
            pool_source = pool_source_val if isinstance(pool_source_val, str) else "config"
            scope_val = self.query_one(
                f"#{self._wid('scope')}", Select
            ).value
            session_id = "__all__" if scope_val == "all" else None
            path = self._controller.randomize_background(
                self._terminal, session_id=session_id, pool_source=pool_source,
            )
            self.app.call_from_thread(self.notify, f"已切换: {path}")
        except Exception as exc:
            self.app.call_from_thread(self.notify, f"失败: {exc}", severity="error")

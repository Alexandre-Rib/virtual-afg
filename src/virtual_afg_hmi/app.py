"""Main window of the HMI: runner controls, one tab per channel with an Apply button, and the output graph."""

from collections.abc import Callable

import dearpygui.dearpygui as dpg

from virtual_afg import CHANNEL_COUNT, Waveform
from virtual_afg_hmi.runner_link import RunnerLink
from virtual_afg_hmi.settings import SELECTABLE_WAVEFORMS, ChannelSettings
from virtual_afg_hmi.trace import Trace

# Time span shown at start, and the least history kept, in seconds.
GRAPH_WINDOW_SECONDS = 2.0
# Most history kept, whatever the zoom, in seconds: bounds the memory and the drawing cost.
MAX_HISTORY_SECONDS = 60.0
DEFAULT_CYCLE_TIME_MS = 1.0

# Simulated time drawn after a channel is switched on before the value axis is fitted once, in seconds.
VALUE_FIT_DELAY = 0.5

# Settings shown only for some waveforms.
_WAVEFORM_SPECIFIC_SETTINGS = {"duty_cycle": Waveform.SQUARE, "symmetry": Waveform.TRIANGLE}


class HmiApplication:
    """Holds the settings of every channel, drives the runner and builds the window."""

    def __init__(self) -> None:
        self._settings = {channel: ChannelSettings.initial() for channel in range(1, CHANNEL_COUNT + 1)}
        self._link = RunnerLink()
        self._trace: Trace | None = None
        self._is_exit_shown = True  # No runner yet: nothing to report.
        self._is_ready_shown = True
        # On/off state of each channel as last applied to the runner: only channels on are drawn.
        self._is_applied_on = {channel: False for channel in self._settings}
        self._value_fit_time: float | None = None
        self._is_time_axis_released = False
        self._drawn_limits: tuple[float, float] | None = None

    def run(self) -> None:
        dpg.create_context()
        try:
            self._build_window()
            dpg.create_viewport(title="Virtual AFG", width=900, height=760)
            dpg.setup_dearpygui()
            dpg.show_viewport()
            dpg.set_primary_window("main_window", True)
            while dpg.is_dearpygui_running():
                self._poll_runner()
                dpg.render_dearpygui_frame()
        finally:
            self._link.close()
            dpg.destroy_context()

    def _build_window(self) -> None:
        with dpg.window(tag="main_window"):
            self._build_runner_controls()
            with dpg.tab_bar():
                for channel in self._settings:
                    with dpg.tab(label=f"Channel {channel}"):
                        self._build_channel_panel(channel)
            dpg.add_text("", tag="status")
            self._build_graph()

    def _build_runner_controls(self) -> None:
        with dpg.group(horizontal=True):
            dpg.add_input_double(
                label="Cycle time (ms)",
                tag="cycle_time_ms",
                default_value=DEFAULT_CYCLE_TIME_MS,
                width=120,
                format="%.3f",
                min_value=0.001,
                min_clamped=True,
            )
            dpg.add_button(label="Launch runner", callback=self._on_launch)
            dpg.add_button(label="Run", callback=lambda: self._send_command(self._link.run, "running"))
            dpg.add_button(label="Stop", callback=lambda: self._send_command(self._link.stop, "stopped"))
            dpg.add_button(label="Quit runner", callback=lambda: self._send_command(self._link.quit, "quitting", needs_ready=False))
            dpg.add_text("Runner: not launched", tag="runner_status")

    def _build_channel_panel(self, channel: int) -> None:
        settings = self._settings[channel]
        dpg.add_checkbox(
            label="Enabled", default_value=settings.enabled, callback=self._on_change, user_data=(channel, "enabled")
        )
        dpg.add_combo(
            label="Waveform",
            items=[waveform.value for waveform in SELECTABLE_WAVEFORMS],
            default_value=settings.waveform.value,
            width=200,
            callback=self._on_waveform_change,
            user_data=channel,
        )
        self._add_number(channel, "frequency", "Frequency (Hz)", minimum=0.001)
        self._add_number(channel, "amplitude_pp", "Amplitude (peak to peak)", minimum=0.0)
        self._add_number(channel, "offset", "Offset")
        self._add_number(channel, "phase", "Phase (degrees)", minimum=0.0, maximum=359.999)
        self._add_number(channel, "duty_cycle", "Duty cycle (0 to 1)", minimum=0.0, maximum=1.0)
        self._add_number(channel, "symmetry", "Symmetry (0 to 1)", minimum=0.0, maximum=1.0)
        dpg.add_button(label="Apply", width=120, callback=self._on_apply, user_data=channel)
        self._show_waveform_specific_settings(channel)

    def _add_number(
        self, channel: int, name: str, label: str, minimum: float | None = None, maximum: float | None = None
    ) -> None:
        dpg.add_input_double(
            label=label,
            tag=_tag(channel, name),
            default_value=getattr(self._settings[channel], name),
            width=200,
            format="%.3f",
            min_value=minimum if minimum is not None else 0.0,
            min_clamped=minimum is not None,
            max_value=maximum if maximum is not None else 0.0,
            max_clamped=maximum is not None,
            callback=self._on_change,
            user_data=(channel, name),
        )

    def _build_graph(self) -> None:
        # The axes are never forced: the data slide (time relative to the last sample), so that a zoom made
        # with the mouse holds while the signal runs. A double click fits the view to the data (built in).
        with dpg.group(horizontal=True):
            dpg.add_checkbox(label="Pause (freeze the graph, samples received meanwhile are dropped)", tag="pause")
            dpg.add_text("t = 0.000 s", tag="time_text")
            dpg.add_text("(mouse wheel: zoom, drag: pan, double click: fit)")
        with dpg.plot(label="Output", height=-1, width=-1, tag="plot"):
            dpg.add_plot_legend()
            dpg.add_plot_axis(dpg.mvXAxis, label="Time relative to the last sample (s)", tag="time_axis")
            # Initial view only: the limits are released at the first drawing of data (see _draw).
            dpg.set_axis_limits("time_axis", -GRAPH_WINDOW_SECONDS, 0.0)
            with dpg.plot_axis(dpg.mvYAxis, label="Value", tag="value_axis"):
                for channel in self._settings:
                    dpg.add_line_series([], [], label=f"CH{channel}", tag=f"series_{channel}", show=False)

    def _on_launch(self) -> None:
        if self._link.is_launched:
            dpg.set_value("status", "The runner is already launched: quit it first to change the cycle time.")
            return
        cycle_time = dpg.get_value("cycle_time_ms") / 1000.0
        self._link.launch(cycle_time)
        self._trace = Trace(cycle_time, GRAPH_WINDOW_SECONDS, MAX_HISTORY_SECONDS)
        for channel in self._settings:  # A new runner starts with every channel off.
            self._show_channel(channel, False)
        self._is_exit_shown = False
        dpg.configure_item("cycle_time_ms", enabled=False)
        self._is_ready_shown = False
        dpg.set_value("runner_status", "Runner: starting")
        dpg.set_value("status", "")

    def _send_command(self, send: Callable[[], None], state: str, needs_ready: bool = True) -> None:
        if not self._link.is_launched:
            dpg.set_value("status", "The runner is not launched.")
            return
        if needs_ready and not self._link.is_ready:
            dpg.set_value("status", "The runner is starting: try again.")
            return
        send()
        dpg.set_value("runner_status", f"Runner: {state}")

    def _on_change(self, sender: int | str, value: object, user_data: tuple[int, str]) -> None:
        channel, name = user_data
        self._settings[channel] = self._settings[channel].with_value(name, value)

    def _on_waveform_change(self, sender: int | str, value: str, channel: int) -> None:
        self._settings[channel] = self._settings[channel].with_value("waveform", Waveform(value))
        self._show_waveform_specific_settings(channel)

    def _show_waveform_specific_settings(self, channel: int) -> None:
        waveform = self._settings[channel].waveform
        for name, owner in _WAVEFORM_SPECIFIC_SETTINGS.items():
            dpg.configure_item(_tag(channel, name), show=waveform is owner)

    def _on_apply(self, sender: int | str, value: object, channel: int) -> None:
        if not self._link.is_launched:
            dpg.set_value("status", "The runner is not launched: nothing sent.")
            return
        if not self._link.is_ready:
            dpg.set_value("status", "The runner is starting: nothing sent, try again.")
            return
        settings = self._settings[channel]
        inputs = settings.to_inputs(channel)
        self._link.apply(inputs)
        self._show_channel(channel, settings.enabled)
        dpg.set_value("status", f"Channel {channel} applied: {inputs}")

    def _draw(self, trace: Trace, limits: tuple[float, float]) -> None:
        """Draw the visible part of the trace; the time axis is relative to the last sample."""
        self._drawn_limits = limits
        view_start, view_stop = limits
        # Keep as much history as the view shows: after a zoom out, the left part fills as time goes by.
        trace.window = max(GRAPH_WINDOW_SECONDS, -view_start)
        end_time = trace.end_time
        buckets = max(100, dpg.get_item_rect_size("plot")[0])
        for channel, is_on in self._is_applied_on.items():
            if is_on:
                times, values = trace.envelope(channel, end_time + view_start, end_time + view_stop, buckets)
                dpg.set_value(f"series_{channel}", [[time - end_time for time in times], values])
        dpg.set_value("time_text", f"t = {trace.end_time:.3f} s")
        if not self._is_time_axis_released:
            self._is_time_axis_released = True
            dpg.set_axis_limits_auto("time_axis")
        if self._value_fit_time is not None and trace.end_time >= self._value_fit_time:
            # One-shot fit of the values, once a channel just switched on has drawn a while: the axis stays
            # free for the mouse.
            self._value_fit_time = None
            dpg.fit_axis_data("value_axis")

    def _show_channel(self, channel: int, is_on: bool) -> None:
        """Draw a channel only while it is on, as last applied (the graph shows what the runner emits)."""
        if is_on and not self._is_applied_on[channel] and self._trace is not None:
            self._value_fit_time = self._trace.end_time + VALUE_FIT_DELAY
        self._is_applied_on[channel] = is_on
        if not is_on:
            dpg.set_value(f"series_{channel}", [[], []])
        dpg.configure_item(f"series_{channel}", show=is_on)

    def _poll_runner(self) -> None:
        """Once per frame: draw the samples received, and report the end of the runner process."""

        batches = self._link.receive()
        trace = self._trace
        if trace is not None:
            is_paused = dpg.get_value("pause")
            if not is_paused:
                for batch in batches:
                    trace.add(batch)
            # Redraw on new samples, and on a zoom or a pan (also while paused).
            limits = tuple(dpg.get_axis_limits("time_axis"))
            if (batches and not is_paused) or limits != self._drawn_limits:
                self._draw(trace, limits)

        if self._link.is_ready and not self._is_ready_shown:
            self._is_ready_shown = True
            cycle_time_ms = dpg.get_value("cycle_time_ms")
            dpg.set_value("runner_status", f"Runner: stopped (cycle time {cycle_time_ms:g} ms)")

        exit_code = self._link.exit_code()
        if exit_code is not None and not self._is_exit_shown:
            self._is_exit_shown = True
            dpg.configure_item("cycle_time_ms", enabled=True)
            dpg.set_value("runner_status", f"Runner: exited (code {exit_code})")


def _tag(channel: int, name: str) -> str:
    return f"channel_{channel}_{name}"

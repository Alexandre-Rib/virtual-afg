"""Main window of the HMI: one tab per channel, an Apply button, and the output graph."""

import dearpygui.dearpygui as dpg

from virtual_afg import CHANNEL_COUNT, Waveform
from virtual_afg_hmi.settings import SELECTABLE_WAVEFORMS, ChannelSettings

GRAPH_WINDOW_SECONDS = 2.0

# Settings shown only for some waveforms.
_WAVEFORM_SPECIFIC_SETTINGS = {"duty_cycle": Waveform.SQUARE, "symmetry": Waveform.TRIANGLE}


class HmiApplication:
    """Holds the settings of every channel and builds the window."""

    def __init__(self) -> None:
        self._settings = {channel: ChannelSettings.initial() for channel in range(1, CHANNEL_COUNT + 1)}

    def run(self) -> None:
        dpg.create_context()
        self._build_window()
        dpg.create_viewport(title="Virtual AFG", width=900, height=720)
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window("main_window", True)
        dpg.start_dearpygui()
        dpg.destroy_context()

    def _build_window(self) -> None:
        with dpg.window(tag="main_window"):
            with dpg.tab_bar():
                for channel in self._settings:
                    with dpg.tab(label=f"Channel {channel}"):
                        self._build_channel_panel(channel)
            dpg.add_text("", tag="status")
            self._build_graph()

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
        with dpg.plot(label="Output", height=-1, width=-1):
            dpg.add_plot_legend()
            dpg.add_plot_axis(dpg.mvXAxis, label="Time (s)", tag="time_axis")
            dpg.set_axis_limits("time_axis", 0.0, GRAPH_WINDOW_SECONDS)
            with dpg.plot_axis(dpg.mvYAxis, label="Value", tag="value_axis"):
                for channel in self._settings:
                    dpg.add_line_series([], [], label=f"CH{channel}", tag=f"series_{channel}")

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
        inputs = self._settings[channel].to_inputs(channel)
        # Not connected to the runner yet: show what would be sent.
        dpg.set_value("status", f"Channel {channel} ready to send (runner not connected): {inputs}")


def _tag(channel: int, name: str) -> str:
    return f"channel_{channel}_{name}"

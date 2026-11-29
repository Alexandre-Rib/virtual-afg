from virtual_afg import ChannelConfiguration, POINT_CAPACITY, Waveform
from virtual_afg_hmi.settings import ChannelSettings


def test_initial_settings_are_accepted_by_the_core() -> None:
    for waveform in (Waveform.SINE, Waveform.SQUARE, Waveform.TRIANGLE):
        inputs = ChannelSettings.initial().with_value("waveform", waveform).to_inputs(2)
        assert inputs["channel"] == 2
        assert inputs["waveform"] == waveform.value
        del inputs["channel"]
        configuration = ChannelConfiguration.from_inputs(
            **inputs,
            interpolation="LINEAR",
            point_count=1,
            point_phases=[0.0] * POINT_CAPACITY,
            point_values=[0.0] * POINT_CAPACITY,
        )
        assert configuration is not None
        assert configuration.waveform is waveform


def test_with_value_changes_one_setting_only() -> None:
    initial = ChannelSettings.initial()
    changed = initial.with_value("frequency", 50.0)
    assert changed.frequency == 50.0
    assert changed.with_value("frequency", initial.frequency) == initial

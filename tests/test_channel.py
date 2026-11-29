from typing import Any

import pytest

from virtual_afg.channel import POINT_CAPACITY, Channel, ChannelConfiguration
from virtual_afg.waveform import Interpolation, Waveform


def _inputs(**overrides: Any) -> dict[str, Any]:
    inputs: dict[str, Any] = {
        "enabled": True,
        "waveform": "SINE",
        "frequency": 1.0,
        "amplitude_pp": 2.0,
        "offset": 0.0,
        "phase": 0.0,
        "duty_cycle": 0.5,
        "symmetry": 0.5,
        "interpolation": "LINEAR",
        "point_count": 1,
        "point_phases": [0.0] * POINT_CAPACITY,
        "point_values": [0.0] * POINT_CAPACITY,
    }
    inputs.update(overrides)
    return inputs


def test_valid_sine_keeps_only_common_fields() -> None:
    configuration = ChannelConfiguration.from_inputs(**_inputs())
    assert configuration is not None
    assert configuration.waveform is Waveform.SINE
    assert configuration.duty_cycle is None
    assert configuration.symmetry is None
    assert configuration.interpolation is None
    assert configuration.point_phases is None


def test_arbitrary_keeps_only_used_points() -> None:
    phases = [0.0, 90.0, 180.0] + [0.0] * (POINT_CAPACITY - 3)
    values = [0.0, 1.0, -1.0] + [0.0] * (POINT_CAPACITY - 3)
    configuration = ChannelConfiguration.from_inputs(
        **_inputs(waveform="ARBITRARY", interpolation="STEP", point_count=3, point_phases=phases, point_values=values)
    )
    assert configuration is not None
    assert configuration.interpolation is Interpolation.STEP
    assert configuration.point_phases == (0.0, 90.0, 180.0)
    assert configuration.point_values == (0.0, 1.0, -1.0)


@pytest.mark.parametrize(
    "overrides",
    [
        {"enabled": 1},
        {"waveform": "SAWTOOTH"},
        {"frequency": 0.0},
        {"frequency": -1.0},
        {"frequency": float("nan")},
        {"frequency": float("inf")},
        {"frequency": 10**400},
        {"offset": -(10**400)},
        {"amplitude_pp": -0.1},
        {"offset": float("nan")},
        {"phase": 360.0},
        {"phase": -1.0},
        {"waveform": "SQUARE", "duty_cycle": 1.1},
        {"waveform": "SQUARE", "duty_cycle": -0.1},
        {"waveform": "TRIANGLE", "symmetry": 2.0},
        {"waveform": "ARBITRARY", "interpolation": "CUBIC"},
        {"waveform": "ARBITRARY", "point_count": 0},
        {"waveform": "ARBITRARY", "point_count": POINT_CAPACITY + 1},
        {"waveform": "ARBITRARY", "point_count": 2.0},
        {"waveform": "ARBITRARY", "point_count": 2, "point_phases": [90.0, 90.0]},
        {"waveform": "ARBITRARY", "point_count": 2, "point_phases": [90.0, 45.0]},
        {"waveform": "ARBITRARY", "point_count": 1, "point_phases": [360.0]},
        {"waveform": "ARBITRARY", "point_count": 1, "point_values": [1.5]},
        {"waveform": "ARBITRARY", "point_count": 1, "point_values": [10**400]},
        {"waveform": "ARBITRARY", "point_count": 3, "point_phases": [0.0, 1.0], "point_values": [0.0, 0.0]},
    ],
)
def test_out_of_domain_input_gives_none(overrides: dict[str, Any]) -> None:
    assert ChannelConfiguration.from_inputs(**_inputs(**overrides)) is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"waveform": "SINE", "duty_cycle": 5.0, "symmetry": float("nan"), "point_count": 0},
        {"waveform": "SQUARE", "symmetry": 5.0, "interpolation": "CUBIC"},
        {"waveform": "TRIANGLE", "duty_cycle": 5.0, "point_count": 2.0},
        {"waveform": "ARBITRARY", "duty_cycle": 5.0, "symmetry": -1.0},
    ],
)
def test_validation_ignores_inputs_of_other_waveforms(overrides: dict[str, Any]) -> None:
    assert ChannelConfiguration.from_inputs(**_inputs(**overrides)) is not None


def test_unconfigured_channel_outputs_zero() -> None:
    assert Channel().output(0.25) == 0.0


def test_output_scales_with_amplitude_and_offset() -> None:
    channel = Channel()
    channel.configuration = ChannelConfiguration.from_inputs(**_inputs(amplitude_pp=4.0, offset=1.0))
    assert channel.output(0.25) == pytest.approx(3.0)


def test_disabled_channel_outputs_zero() -> None:
    channel = Channel()
    channel.configuration = ChannelConfiguration.from_inputs(**_inputs(enabled=False, offset=1.0))
    assert channel.output(0.25) == 0.0


def test_phase_shift_in_degrees() -> None:
    channel = Channel()
    channel.configuration = ChannelConfiguration.from_inputs(**_inputs(phase=90.0))
    assert channel.output(0.0) == pytest.approx(1.0)


def test_phase_follows_the_time_modulo_one_period() -> None:
    channel = Channel()
    channel.configuration = ChannelConfiguration.from_inputs(**_inputs(frequency=3.0))
    # 3 Hz at 1.75 s: 5.25 periods, so the phase is 0.25 and the sine is at its maximum.
    assert channel.output(1.75) == pytest.approx(1.0)

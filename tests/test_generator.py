import math

import pytest

from virtual_afg.generator import FunctionGenerator


def _outputs(generator: FunctionGenerator) -> tuple[float, float, float, float]:
    return (generator.channel_1, generator.channel_2, generator.channel_3, generator.channel_4)


def _configure(generator: FunctionGenerator, channel: int, **inputs: object) -> None:
    """Write the inputs, raise apply for one cycle, then lower it for one cycle."""
    generator.channel = channel
    for name, value in inputs.items():
        setattr(generator, name, value)
    generator.apply = True
    generator.do_cycle()
    generator.apply = False
    generator.do_cycle()


@pytest.mark.parametrize("cycle_time", [0.0, -0.001, float("nan"), float("inf"), True, 10**400])
def test_invalid_cycle_time_raises(cycle_time: float) -> None:
    with pytest.raises(ValueError):
        FunctionGenerator(cycle_time)


def test_initial_outputs_are_zero() -> None:
    generator = FunctionGenerator(0.001)
    assert _outputs(generator) == (0.0, 0.0, 0.0, 0.0)
    generator.do_cycle()
    assert _outputs(generator) == (0.0, 0.0, 0.0, 0.0)


def test_apply_on_first_cycle_is_an_edge() -> None:
    generator = FunctionGenerator(0.25)
    generator.enabled = True
    generator.amplitude_pp = 2.0
    generator.apply = True
    generator.do_cycle()
    # Inputs written at the start of the cycle, output read at its end: phase 0.25, sin = 1.
    assert generator.channel_1 == pytest.approx(1.0)


def test_apply_changes_only_the_selected_channel() -> None:
    generator = FunctionGenerator(0.001)
    _configure(generator, 3, enabled=True, waveform="SQUARE", amplitude_pp=2.0, offset=5.0)
    assert _outputs(generator) == (0.0, 0.0, 6.0, 0.0)


def test_apply_held_true_does_not_reapply() -> None:
    generator = FunctionGenerator(0.001)
    generator.enabled = True
    generator.waveform = "SQUARE"
    generator.amplitude_pp = 2.0
    generator.apply = True
    generator.do_cycle()
    generator.offset = 10.0
    generator.do_cycle()
    assert generator.channel_1 == pytest.approx(1.0)


def test_inputs_change_nothing_without_edge() -> None:
    generator = FunctionGenerator(0.001)
    generator.enabled = True
    generator.offset = 3.0
    generator.do_cycle()
    assert generator.channel_1 == 0.0


def test_out_of_domain_edge_keeps_previous_configuration() -> None:
    generator = FunctionGenerator(0.001)
    _configure(generator, 1, enabled=True, waveform="SQUARE", amplitude_pp=2.0)
    _configure(generator, 1, offset=4.0, duty_cycle=1.5)
    assert generator.channel_1 == pytest.approx(1.0)


def test_integer_beyond_float_range_ignores_edge() -> None:
    generator = FunctionGenerator(0.001)
    _configure(generator, 1, enabled=True, waveform="SQUARE", amplitude_pp=2.0)
    _configure(generator, 1, offset=4.0, frequency=10**400)
    assert generator.channel_1 == pytest.approx(1.0)


@pytest.mark.parametrize("channel", [0, 5, 2.0, True])
def test_out_of_domain_channel_ignores_edge(channel: object) -> None:
    generator = FunctionGenerator(0.001)
    _configure(generator, channel, enabled=True, waveform="SQUARE", offset=1.0)  # type: ignore[arg-type]
    assert _outputs(generator) == (0.0, 0.0, 0.0, 0.0)


def test_time_is_cycle_count_times_cycle_time() -> None:
    generator = FunctionGenerator(0.125)
    assert generator.time == 0.0
    for _ in range(3):
        generator.do_cycle()
    assert generator.time == 0.375


def test_output_is_a_function_of_the_common_time() -> None:
    # Configured at the 4th cycle: the sine is already where it would be had it run since time 0.
    generator = FunctionGenerator(0.01)
    for _ in range(3):
        generator.do_cycle()
    _configure(generator, 1, enabled=True, frequency=7.0, amplitude_pp=2.0)
    for _ in range(50):
        generator.do_cycle()
        assert generator.channel_1 == pytest.approx(math.sin(2.0 * math.pi * 7.0 * generator.time), abs=1e-9)


def test_frequency_change_jumps_to_the_common_time_base() -> None:
    # Sine at 1 Hz, switched to 2 Hz at the 7th cycle (end at 0.35 s): the phase becomes 2 × 0.35 = 0.7.
    generator = FunctionGenerator(0.05)
    _configure(generator, 1, enabled=True, amplitude_pp=2.0)
    for _ in range(4):
        generator.do_cycle()
    generator.frequency = 2.0
    generator.apply = True
    generator.do_cycle()
    assert generator.time == pytest.approx(0.35)
    assert generator.channel_1 == pytest.approx(math.sin(2.0 * math.pi * 0.7))


def test_channels_configured_at_different_cycles_are_aligned() -> None:
    generator = FunctionGenerator(0.125)
    generator.enabled = True
    generator.amplitude_pp = 2.0
    _configure(generator, 1)
    _configure(generator, 2)
    for _ in range(8):
        generator.do_cycle()
        assert generator.channel_2 == pytest.approx(generator.channel_1, abs=1e-12)


def test_phase_input_is_a_true_phase_shift_between_channels() -> None:
    # 1 Hz with cycles of 0.125 s: channel 2 shifted by 90 degrees is a cosine when channel 1 is a sine.
    generator = FunctionGenerator(0.125)
    generator.enabled = True
    generator.amplitude_pp = 2.0
    _configure(generator, 1, phase=0.0)
    _configure(generator, 2, phase=90.0)
    for _ in range(8):
        generator.do_cycle()
        assert generator.channel_2 == pytest.approx(math.cos(2.0 * math.pi * generator.time), abs=1e-12)


def test_point_cloud_through_array_inputs() -> None:
    generator = FunctionGenerator(0.25)
    generator.point_phases[0:4] = [0.0, 90.0, 180.0, 270.0]
    generator.point_values[0:4] = [0.0, 1.0, 0.0, -1.0]
    generator.channel = 4
    generator.enabled = True
    generator.waveform = "ARBITRARY"
    generator.interpolation = "STEP"
    generator.point_count = 4
    generator.amplitude_pp = 2.0
    generator.apply = True
    values = []
    for _ in range(4):
        generator.do_cycle()
        values.append(generator.channel_4)
    assert values == pytest.approx([1.0, 0.0, -1.0, 0.0])


def test_deterministic_outputs() -> None:
    def run() -> list[float]:
        generator = FunctionGenerator(0.001)
        _configure(generator, 2, enabled=True, waveform="TRIANGLE", frequency=37.0, amplitude_pp=3.0, symmetry=0.3)
        samples = []
        for _ in range(1000):
            generator.do_cycle()
            samples.append(generator.channel_2)
        return samples

    assert run() == run()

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


@pytest.mark.parametrize("cycle_time", [0.0, -0.001, float("nan"), float("inf"), True])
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


@pytest.mark.parametrize("channel", [0, 5, 2.0, True])
def test_out_of_domain_channel_ignores_edge(channel: object) -> None:
    generator = FunctionGenerator(0.001)
    _configure(generator, channel, enabled=True, waveform="SQUARE", offset=1.0)  # type: ignore[arg-type]
    assert _outputs(generator) == (0.0, 0.0, 0.0, 0.0)


def test_frequency_change_keeps_the_signal_continuous() -> None:
    # Cycle of 0.05 s, sine at 1 Hz: after 5 cycles the phase is 0.25. Switching to 2 Hz must keep it.
    generator = FunctionGenerator(0.05)
    generator.enabled = True
    generator.amplitude_pp = 2.0
    generator.apply = True
    for _ in range(5):
        generator.do_cycle()
    generator.apply = False
    generator.do_cycle()  # phase 0.30
    generator.frequency = 2.0
    generator.apply = True
    generator.do_cycle()  # phase 0.30 + 2 × 0.05 = 0.40
    assert generator.channel_1 == pytest.approx(0.5877852522924731)


def test_channel_configured_later_lags_by_the_elapsed_cycles() -> None:
    # 1 Hz with cycles of 0.125 s: channel 2 is configured two cycles after channel 1, so its running
    # phase lags by 0.25 period (90 degrees). A phase shift of 90 degrees on channel 2 compensates it.
    generator = FunctionGenerator(0.125)
    generator.enabled = True
    generator.amplitude_pp = 2.0
    _configure(generator, 1, phase=0.0)
    _configure(generator, 2, phase=90.0)
    for _ in range(8):
        generator.do_cycle()
        assert generator.channel_2 == pytest.approx(generator.channel_1, abs=1e-12)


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

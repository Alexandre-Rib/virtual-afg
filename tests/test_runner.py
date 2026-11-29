from collections.abc import Iterable

import pytest

from virtual_afg import FunctionGenerator
from virtual_afg_runner.protocol import (
    MAX_BATCH_CYCLES,
    Command,
    CommandMessage,
    SampleBatch,
    encode_command,
)
from virtual_afg_runner.runner import STOPPED_POLL_TIMEOUT, Runner, batch_cycles_for, run_loop

RUN = CommandMessage(Command.RUN)
STOP = CommandMessage(Command.STOP)
QUIT = CommandMessage(Command.QUIT)

# Constant output: offset 1 on a sine of amplitude 0.
CONSTANT_INPUTS = {"enabled": True, "waveform": "SINE", "frequency": 1.0, "amplitude_pp": 0.0, "offset": 1.0}


def _apply(channel: int, **inputs: object) -> CommandMessage:
    return CommandMessage(Command.APPLY, {"channel": channel, **inputs})


def _running_runner(batch_cycles: int = 100) -> Runner:
    runner = Runner(FunctionGenerator(0.001), batch_cycles)
    runner.handle(RUN)
    return runner


def _last_outputs(runner: Runner, cycles: int) -> tuple[float, ...]:
    """Run some cycles, then one more that flushes; return the outputs of the last cycle."""
    for _ in range(cycles):
        runner.step()
    batch = runner.handle(STOP)
    assert batch is not None
    runner.handle(RUN)
    return tuple(batch.values[-1])


@pytest.mark.parametrize(("cycle_time", "expected"), [(0.001, 50), (0.05, 1), (1.0, 1), (0.0001, 500), (1e-6, 500)])
def test_batch_cycles_cover_50_ms_within_bounds(cycle_time: float, expected: int) -> None:
    assert batch_cycles_for(cycle_time) == expected
    assert 1 <= batch_cycles_for(cycle_time) <= MAX_BATCH_CYCLES


@pytest.mark.parametrize("batch_cycles", [0, -1, 2.0, True])
def test_invalid_batch_cycles_raise(batch_cycles: int) -> None:
    with pytest.raises(ValueError):
        Runner(FunctionGenerator(0.001), batch_cycles)


def test_starts_stopped() -> None:
    runner = Runner(FunctionGenerator(0.001), 10)
    assert not runner.is_running
    assert not runner.is_quit_requested
    assert runner.cycle_count == 0


def test_apply_makes_a_rising_edge_then_lowers_apply() -> None:
    generator = FunctionGenerator(0.001)
    runner = Runner(generator, 100)
    runner.handle(RUN)
    runner.handle(_apply(2, **CONSTANT_INPUTS))
    runner.step()
    assert generator.apply is True
    assert generator.channel_2 == 1.0
    runner.step()
    assert generator.apply is False


def test_queued_applies_are_handled_two_cycles_apart_in_order() -> None:
    generator = FunctionGenerator(0.001)
    runner = Runner(generator, 100)
    runner.handle(RUN)
    runner.handle(_apply(1, **CONSTANT_INPUTS))
    runner.handle(_apply(3, **{**CONSTANT_INPUTS, "offset": 3.0}))
    runner.step()
    assert (generator.channel_1, generator.channel_3) == (1.0, 0.0)
    runner.step()
    assert generator.channel_3 == 0.0
    runner.step()
    assert (generator.channel_1, generator.channel_3) == (1.0, 3.0)


def test_apply_inputs_not_given_keep_their_previous_value() -> None:
    generator = FunctionGenerator(0.001)
    runner = Runner(generator, 100)
    runner.handle(RUN)
    runner.handle(_apply(1, **CONSTANT_INPUTS))
    runner.handle(_apply(2))
    assert _last_outputs(runner, 4) == (1.0, 1.0, 0.0, 0.0)


def test_out_of_domain_apply_is_ignored_by_the_core() -> None:
    runner = _running_runner()
    runner.handle(_apply(1, **CONSTANT_INPUTS))
    runner.handle(_apply(1, **{**CONSTANT_INPUTS, "offset": 5.0, "frequency": -1.0}))
    assert _last_outputs(runner, 4)[0] == 1.0


def test_integer_beyond_float_range_is_ignored_by_the_core() -> None:
    runner = _running_runner()
    runner.handle(_apply(1, **CONSTANT_INPUTS))
    runner.handle(_apply(1, **{**CONSTANT_INPUTS, "offset": 5.0, "frequency": 10**400}))
    assert _last_outputs(runner, 4)[0] == 1.0


def test_point_lists_are_copied_into_the_core() -> None:
    generator = FunctionGenerator(0.001)
    runner = Runner(generator, 100)
    runner.handle(RUN)
    phases = [0.0, 180.0]
    runner.handle(_apply(1, point_phases=phases))
    runner.step()
    assert generator.point_phases == phases
    assert generator.point_phases is not phases


def test_apply_received_while_stopped_is_handled_after_run() -> None:
    generator = FunctionGenerator(0.001)
    runner = Runner(generator, 100)
    runner.handle(_apply(1, **CONSTANT_INPUTS))
    assert generator.channel_1 == 0.0
    runner.handle(RUN)
    runner.step()
    assert generator.channel_1 == 1.0


def test_batches_are_complete_and_numbered_by_cycle() -> None:
    runner = _running_runner(batch_cycles=3)
    batches = [runner.step() for _ in range(7)]
    assert [batch is not None for batch in batches] == [False, False, True, False, False, True, False]
    assert batches[2].first_cycle == 1 and len(batches[2].values) == 3
    assert batches[5].first_cycle == 4 and len(batches[5].values) == 3


def test_stop_flushes_the_partial_batch_and_run_resumes() -> None:
    runner = _running_runner(batch_cycles=3)
    runner.step()
    runner.step()
    runner.step()
    runner.step()
    batch = runner.handle(STOP)
    assert batch == SampleBatch(4, [(0.0, 0.0, 0.0, 0.0)])
    assert not runner.is_running
    assert runner.handle(STOP) is None
    runner.handle(RUN)
    runner.step()
    assert runner.cycle_count == 5
    assert runner.handle(QUIT) == SampleBatch(5, [(0.0, 0.0, 0.0, 0.0)])
    assert runner.is_quit_requested


def test_samples_are_the_generator_outputs() -> None:
    generator = FunctionGenerator(0.25)
    runner = Runner(generator, 4)
    runner.handle(RUN)
    runner.handle(_apply(4, enabled=True, waveform="SQUARE", frequency=1.0, amplitude_pp=2.0, offset=0.0))
    batch = None
    while batch is None:
        batch = runner.step()
    # Square at 1 Hz sampled every 0.25 s, at the end of cycles 1 to 4: x = 0.25, 0.5, 0.75, 0.
    assert [values[3] for values in batch.values] == [1.0, -1.0, -1.0, 1.0]


class _FakeTime:
    """Simulated wall clock: only sleep and the extra cost given to each cycle make it advance."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, duration: float) -> None:
        self.sleeps.append(duration)
        self.now += duration


class _Script:
    """Feeds the run loop: datagrams to deliver at given receive calls, and the timeouts asked."""

    def __init__(self, datagrams_by_call: dict[int, list[bytes]]) -> None:
        self.datagrams_by_call = datagrams_by_call
        self.timeouts: list[float] = []

    def receive(self, timeout: float) -> Iterable[bytes]:
        self.timeouts.append(timeout)
        return self.datagrams_by_call.get(len(self.timeouts) - 1, [])


def _encoded(*messages: CommandMessage) -> list[bytes]:
    return [encode_command(message) for message in messages]


def test_run_loop_paces_cycles_and_quits() -> None:
    fake_time = _FakeTime()
    script = _Script({0: _encoded(RUN), 3: _encoded(QUIT)})
    sent: list[SampleBatch] = []
    runner = Runner(FunctionGenerator(0.001), 2)
    run_loop(runner, 0.001, script.receive, sent.append, fake_time.clock, fake_time.sleep, lambda: False, log=print)
    assert runner.cycle_count == 3
    assert fake_time.sleeps == pytest.approx([0.001, 0.001, 0.001])
    assert script.timeouts == [STOPPED_POLL_TIMEOUT, 0.0, 0.0, 0.0]
    assert [(batch.first_cycle, len(batch.values)) for batch in sent] == [(1, 2), (3, 1)]


def test_run_loop_accepts_a_late_cycle_without_catching_up() -> None:
    fake_time = _FakeTime()
    runner = Runner(FunctionGenerator(0.001), 100)
    steps = 0
    original_step = runner.step

    def step() -> SampleBatch | None:
        nonlocal steps
        steps += 1
        if steps == 2:
            fake_time.now += 0.0035  # The second cycle is 2.5 cycles late.
        return original_step()

    runner.step = step  # type: ignore[method-assign]
    script = _Script({0: _encoded(RUN), 4: _encoded(QUIT)})
    run_loop(runner, 0.001, script.receive, lambda batch: None, fake_time.clock, fake_time.sleep, lambda: False)
    # Cycle 1 sleeps to 1 ms; cycle 2 ends at 4.5 ms, late: no sleep, next deadline 5.5 ms;
    # cycles 3 and 4 then sleep a full cycle each, without any burst.
    assert fake_time.sleeps == pytest.approx([0.001, 0.001, 0.001])
    assert fake_time.now == pytest.approx(0.0065)


def test_run_loop_ignores_invalid_messages() -> None:
    logs: list[str] = []
    script = _Script({0: [b"garbage", *_encoded(QUIT)]})
    runner = Runner(FunctionGenerator(0.001), 10)
    run_loop(runner, 0.001, script.receive, lambda batch: None, lambda: 0.0, lambda duration: None, lambda: False, logs.append)
    assert runner.is_quit_requested
    assert len(logs) == 1 and logs[0].startswith("ignored message")


def test_run_loop_stops_on_exit_request() -> None:
    script = _Script({0: _encoded(RUN)})
    fake_time = _FakeTime()
    runner = Runner(FunctionGenerator(0.001), 10)
    run_loop(
        runner, 0.001, script.receive, lambda batch: None, fake_time.clock, fake_time.sleep, lambda: runner.cycle_count >= 5
    )
    assert runner.cycle_count == 5
    assert not runner.is_quit_requested

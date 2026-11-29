"""Drive the computation core cycle by cycle and pace it against the wall clock."""

import sys
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from virtual_afg import FunctionGenerator
from virtual_afg_runner.protocol import (
    MAX_BATCH_CYCLES,
    Command,
    CommandMessage,
    ProtocolError,
    SampleBatch,
    decode_command,
)

# Simulated duration covered by one sample batch, in seconds.
BATCH_DURATION = 0.05

# Longest wait for a command while stopped, in seconds: bounds the reaction time to an exit request.
STOPPED_POLL_TIMEOUT = 0.1


def batch_cycles_for(cycle_time: float) -> int:
    """Number of cycles in one sample batch: BATCH_DURATION of simulated time, from 1 to MAX_BATCH_CYCLES."""
    return min(MAX_BATCH_CYCLES, max(1, round(BATCH_DURATION / cycle_time)))


class Runner:
    """Drives a FunctionGenerator: queues the apply requests, runs the cycles, collects the sample batches.

    It knows nothing of the wall clock nor of sockets (see run_loop). It starts stopped. A stop freezes the
    cycle count; a run resumes from it.

    An apply request takes two cycles: its inputs are written with `apply` true for one cycle, then `apply`
    is false for the next one, which makes a rising edge for the core. Requests received meanwhile, or
    while stopped, wait in a queue and are handled in their order of arrival.
    """

    def __init__(self, generator: FunctionGenerator, batch_cycles: int) -> None:
        if type(batch_cycles) is not int or batch_cycles < 1:
            raise ValueError(f"batch_cycles must be a positive integer, got {batch_cycles!r}")
        self._generator = generator
        self._batch_cycles = batch_cycles
        self._pending_applies: deque[Mapping[str, Any]] = deque()
        self._is_apply_raised = False
        self._batch_first_cycle = 0
        self._batch_values: list[tuple[float, float, float, float]] = []
        self._cycle_count = 0
        self.is_running = False
        self.is_quit_requested = False

    @property
    def cycle_count(self) -> int:
        """Number of cycles run so far."""
        return self._cycle_count

    def handle(self, message: CommandMessage) -> SampleBatch | None:
        """Handle a command; return the partial sample batch that a stop or a quit flushes, if any."""
        if message.command is Command.APPLY:
            self._pending_applies.append(message.inputs)
            return None
        if message.command is Command.RUN:
            self.is_running = True
            return None
        if message.command is Command.QUIT:
            self.is_quit_requested = True
        self.is_running = False
        return self._take_batch()

    def step(self) -> SampleBatch | None:
        """Run one cycle; return the sample batch when this cycle completes it."""
        generator = self._generator
        if self._is_apply_raised:
            generator.apply = False
            self._is_apply_raised = False
        elif self._pending_applies:
            for name, value in self._pending_applies.popleft().items():
                setattr(generator, name, list(value) if isinstance(value, list) else value)
            generator.apply = True
            self._is_apply_raised = True
        generator.do_cycle()
        self._cycle_count += 1

        if not self._batch_values:
            self._batch_first_cycle = self._cycle_count
        self._batch_values.append((generator.channel_1, generator.channel_2, generator.channel_3, generator.channel_4))
        if len(self._batch_values) == self._batch_cycles:
            return self._take_batch()
        return None

    def _take_batch(self) -> SampleBatch | None:
        if not self._batch_values:
            return None
        batch = SampleBatch(self._batch_first_cycle, self._batch_values)
        self._batch_values = []
        return batch


def run_loop(
    runner: Runner,
    cycle_time: float,
    receive: Callable[[float], Iterable[bytes]],
    send: Callable[[SampleBatch], None],
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    is_exit_requested: Callable[[], bool],
    log: Callable[[str], None] = lambda text: print(text, file=sys.stderr),
) -> None:
    """Run until a quit command or an exit request.

    receive(timeout) returns the datagrams received within timeout seconds (0: only those already there).
    While running, each cycle is followed by a sleep until its deadline. A late cycle is accepted, never
    caught up: the next deadline is the previous one + cycle_time when on time, now + cycle_time when late.
    """
    deadline: float | None = None
    while not runner.is_quit_requested and not is_exit_requested():
        for data in receive(0.0 if runner.is_running else STOPPED_POLL_TIMEOUT):
            try:
                message = decode_command(data)
            except ProtocolError as error:
                log(f"ignored message: {error}")
                continue
            batch = runner.handle(message)
            if batch is not None:
                send(batch)

        if not runner.is_running:
            deadline = None
            continue
        if deadline is None:
            deadline = clock() + cycle_time
        batch = runner.step()
        if batch is not None:
            send(batch)
        now = clock()
        if now <= deadline:
            sleep(deadline - now)
            deadline += cycle_time
        else:
            deadline = now + cycle_time

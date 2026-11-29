"""The function generator seen from outside: flat inputs, four outputs, one call per cycle."""

import math

from virtual_afg.channel import POINT_CAPACITY, Channel, ChannelConfiguration
from virtual_afg.waveform import Interpolation, Waveform

CHANNEL_COUNT = 4


class FunctionGenerator:
    """Cycle-based function generator with four channels.

    The caller writes the public input attributes, then calls do_cycle(); the outputs channel_1 to
    channel_4 then give the values at the end of that cycle. Time is simulated: each cycle advances by
    cycle_time seconds, whatever the wall clock says. The time is common to all channels.

    A rising edge on `apply` overwrites the configuration of the channel selected by `channel` with the
    current inputs; if one of the inputs used by the selected waveform is out of domain, the edge is
    ignored and the previous configuration is kept.
    """

    def __init__(self, cycle_time: float) -> None:
        if isinstance(cycle_time, bool) or not isinstance(cycle_time, (int, float)) or not _is_finite(cycle_time):
            raise ValueError(f"cycle_time must be a finite number of seconds, got {cycle_time!r}")
        if cycle_time <= 0.0:
            raise ValueError(f"cycle_time must be strictly positive, got {cycle_time!r}")
        self._cycle_time = float(cycle_time)
        self._channels = tuple(Channel() for _ in range(CHANNEL_COUNT))
        self._previous_apply = False
        self._cycle_count = 0

        # Inputs, with their initial values.
        self.channel: int = 1
        self.apply: bool = False
        self.enabled: bool = False
        self.waveform: str = Waveform.SINE.value
        self.frequency: float = 1.0
        self.amplitude_pp: float = 0.0
        self.offset: float = 0.0
        self.phase: float = 0.0
        self.duty_cycle: float = 0.5
        self.symmetry: float = 0.5
        self.interpolation: str = Interpolation.LINEAR.value
        self.point_count: int = 1
        self.point_phases: list[float] = [0.0] * POINT_CAPACITY
        self.point_values: list[float] = [0.0] * POINT_CAPACITY

    @property
    def cycle_time(self) -> float:
        """Duration of one cycle, in seconds."""
        return self._cycle_time

    @property
    def time(self) -> float:
        """Simulated time at the end of the last cycle, in seconds: cycle count × cycle_time (0 at start)."""
        return self._cycle_count * self._cycle_time

    def do_cycle(self) -> None:
        """Run one cycle: handle an edge on apply, advance the time by one cycle; the outputs are then up to date."""
        is_rising_edge = self.apply is True and not self._previous_apply
        self._previous_apply = self.apply is True
        if is_rising_edge:
            self._apply_configuration()
        self._cycle_count += 1

    @property
    def channel_1(self) -> float:
        return self._channels[0].output(self.time)

    @property
    def channel_2(self) -> float:
        return self._channels[1].output(self.time)

    @property
    def channel_3(self) -> float:
        return self._channels[2].output(self.time)

    @property
    def channel_4(self) -> float:
        return self._channels[3].output(self.time)

    def _apply_configuration(self) -> None:
        if type(self.channel) is not int or not 1 <= self.channel <= CHANNEL_COUNT:
            return
        configuration = ChannelConfiguration.from_inputs(
            enabled=self.enabled,
            waveform=self.waveform,
            frequency=self.frequency,
            amplitude_pp=self.amplitude_pp,
            offset=self.offset,
            phase=self.phase,
            duty_cycle=self.duty_cycle,
            symmetry=self.symmetry,
            interpolation=self.interpolation,
            point_count=self.point_count,
            point_phases=self.point_phases,
            point_values=self.point_values,
        )
        if configuration is not None:
            self._channels[self.channel - 1].configuration = configuration


def _is_finite(value: int | float) -> bool:
    """math.isfinite, except that an int beyond the float range is not finite instead of raising OverflowError."""
    try:
        return math.isfinite(value)
    except OverflowError:
        return False

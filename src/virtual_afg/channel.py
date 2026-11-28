"""One output channel: its configuration and its running phase."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any, TypeVar

from virtual_afg.waveform import (
    FULL_TURN_DEGREES,
    Interpolation,
    Waveform,
    arbitrary,
    sine,
    square,
    triangle,
)

POINT_CAPACITY = 128

_EnumerationMember = TypeVar("_EnumerationMember", bound=Enum)


@dataclass(frozen=True)
class ChannelConfiguration:
    """Validated configuration of a channel.

    The fields specific to a waveform are set only for that waveform; they are None otherwise.
    """

    enabled: bool
    waveform: Waveform
    frequency: float
    amplitude_pp: float
    offset: float
    phase: float
    duty_cycle: float | None
    symmetry: float | None
    interpolation: Interpolation | None
    point_phases: tuple[float, ...] | None
    point_values: tuple[float, ...] | None

    @classmethod
    def from_inputs(
        cls,
        *,
        enabled: Any,
        waveform: Any,
        frequency: Any,
        amplitude_pp: Any,
        offset: Any,
        phase: Any,
        duty_cycle: Any,
        symmetry: Any,
        interpolation: Any,
        point_count: Any,
        point_phases: Sequence[Any],
        point_values: Sequence[Any],
    ) -> "ChannelConfiguration | None":
        """Build a configuration from raw input values, or return None if one of them is out of domain.

        Only the inputs used by the selected waveform are checked and kept.
        """
        waveform_member = _to_enumeration(Waveform, waveform)
        if (
            type(enabled) is not bool
            or waveform_member is None
            or not (_is_real(frequency) and frequency > 0.0)
            or not (_is_real(amplitude_pp) and amplitude_pp >= 0.0)
            or not _is_real(offset)
            or not _is_phase(phase)
        ):
            return None

        kept_duty_cycle = None
        kept_symmetry = None
        kept_interpolation = None
        kept_point_phases = None
        kept_point_values = None
        if waveform_member is Waveform.SQUARE:
            if not _is_fraction(duty_cycle):
                return None
            kept_duty_cycle = float(duty_cycle)
        elif waveform_member is Waveform.TRIANGLE:
            if not _is_fraction(symmetry):
                return None
            kept_symmetry = float(symmetry)
        elif waveform_member is Waveform.ARBITRARY:
            kept_interpolation = _to_enumeration(Interpolation, interpolation)
            if kept_interpolation is None or not _is_point_count(point_count):
                return None
            used_phases = tuple(point_phases[:point_count])
            used_values = tuple(point_values[:point_count])
            if not _are_points_valid(point_count, used_phases, used_values):
                return None
            kept_point_phases = tuple(float(value) for value in used_phases)
            kept_point_values = tuple(float(value) for value in used_values)

        return cls(
            enabled=enabled,
            waveform=waveform_member,
            frequency=float(frequency),
            amplitude_pp=float(amplitude_pp),
            offset=float(offset),
            phase=float(phase),
            duty_cycle=kept_duty_cycle,
            symmetry=kept_symmetry,
            interpolation=kept_interpolation,
            point_phases=kept_point_phases,
            point_values=kept_point_values,
        )

    def normalized_value(self, phase: float) -> float:
        """Return the waveform value in [-1, 1] at a normalized phase in [0, 1[."""
        if self.waveform is Waveform.SQUARE:
            return square(phase, self.duty_cycle)  # type: ignore[arg-type]
        if self.waveform is Waveform.TRIANGLE:
            return triangle(phase, self.symmetry)  # type: ignore[arg-type]
        if self.waveform is Waveform.ARBITRARY:
            return arbitrary(phase, self.point_phases, self.point_values, self.interpolation)  # type: ignore[arg-type]
        return sine(phase)


class Channel:
    """An output channel. Its phase runs permanently once configured, even when the channel is off."""

    def __init__(self) -> None:
        self.configuration: ChannelConfiguration | None = None
        self._phase = 0.0

    @property
    def phase(self) -> float:
        """Running phase, normalized in [0, 1[, without the phase shift of the configuration."""
        return self._phase

    def advance(self, cycle_time: float) -> None:
        """Advance the phase by one cycle of the given duration, in seconds."""
        if self.configuration is not None:
            self._phase = (self._phase + self.configuration.frequency * cycle_time) % 1.0

    def output(self) -> float:
        """Return the output value: 0 when never configured or off."""
        configuration = self.configuration
        if configuration is None or not configuration.enabled:
            return 0.0
        shifted_phase = (self._phase + configuration.phase / FULL_TURN_DEGREES) % 1.0
        return configuration.offset + configuration.amplitude_pp / 2.0 * configuration.normalized_value(shifted_phase)


def _is_real(value: Any) -> bool:
    """True for a finite int or float (bool excluded)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_fraction(value: Any) -> bool:
    return _is_real(value) and 0.0 <= value <= 1.0


def _is_phase(value: Any) -> bool:
    """True for a phase in degrees, in [0, 360[."""
    return _is_real(value) and 0.0 <= value < FULL_TURN_DEGREES


def _is_point_count(value: Any) -> bool:
    return type(value) is int and 1 <= value <= POINT_CAPACITY


def _are_points_valid(point_count: int, point_phases: tuple[Any, ...], point_values: tuple[Any, ...]) -> bool:
    return (
        len(point_phases) == point_count
        and len(point_values) == point_count
        and all(_is_phase(value) for value in point_phases)
        and all(later > earlier for earlier, later in zip(point_phases, point_phases[1:]))
        and all(_is_real(value) and -1.0 <= value <= 1.0 for value in point_values)
    )


def _to_enumeration(enumeration: type[_EnumerationMember], value: Any) -> _EnumerationMember | None:
    """Return the member whose value is the given string, or None."""
    try:
        return enumeration(value)
    except ValueError:
        return None

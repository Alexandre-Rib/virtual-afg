"""Normalized waveforms: pure functions of the phase, without state nor notion of time.

Every function receives a normalized phase in [0, 1[ (one period) and returns a value in [-1, 1].
"""

import math
from bisect import bisect_right
from collections.abc import Sequence
from enum import Enum

FULL_TURN_DEGREES = 360.0


class Waveform(Enum):
    """Waveform of a channel. Square and PWM (Pulse Width Modulation) are the same waveform."""

    SINE = "SINE"
    SQUARE = "SQUARE"
    TRIANGLE = "TRIANGLE"
    ARBITRARY = "ARBITRARY"


class Interpolation(Enum):
    """Interpolation between two points of an arbitrary waveform."""

    LINEAR = "LINEAR"
    STEP = "STEP"


def sine(phase: float) -> float:
    """Return sin(2π × phase): starts at 0 and rises."""
    return math.sin(2.0 * math.pi * phase)


def square(phase: float, duty_cycle: float) -> float:
    """Return +1 while phase < duty_cycle, -1 afterwards (duty_cycle in [0, 1])."""
    return 1.0 if phase < duty_cycle else -1.0


def triangle(phase: float, symmetry: float) -> float:
    """Rise from -1 to +1 on [0, symmetry[, then fall back to -1 on [symmetry, 1[.

    symmetry 0 gives a falling sawtooth, symmetry 1 a rising sawtooth.
    """
    if phase < symmetry:
        return -1.0 + 2.0 * phase / symmetry
    return 1.0 - 2.0 * (phase - symmetry) / (1.0 - symmetry)


def arbitrary(
    phase: float,
    point_phases: Sequence[float],
    point_values: Sequence[float],
    interpolation: Interpolation,
) -> float:
    """Return the value of a periodic point cloud at the given phase.

    point_phases are in degrees, in [0, 360[, strictly increasing, with at least one point; point_values
    has the same length. The signal wraps from the last point to the first one through 360 degrees.
    """
    point_count = len(point_phases)
    angle = phase * FULL_TURN_DEGREES
    # Index of the last point at or before the angle; -1 when the angle is before the first point.
    index = bisect_right(point_phases, angle) - 1
    start = index % point_count
    if interpolation is Interpolation.STEP:
        return point_values[start]
    end = (index + 1) % point_count
    start_phase = point_phases[start] - (FULL_TURN_DEGREES if index < 0 else 0.0)
    end_phase = point_phases[end] + (FULL_TURN_DEGREES if index + 1 >= point_count else 0.0)
    fraction = (angle - start_phase) / (end_phase - start_phase)
    return point_values[start] + fraction * (point_values[end] - point_values[start])

import pytest

from virtual_afg.waveform import Interpolation, arbitrary, sine, square, triangle


@pytest.mark.parametrize(
    ("phase", "expected"),
    [(0.0, 0.0), (0.25, 1.0), (0.5, 0.0), (0.75, -1.0)],
)
def test_sine_remarkable_points(phase: float, expected: float) -> None:
    assert sine(phase) == pytest.approx(expected, abs=1e-12)


def test_square_switches_at_duty_cycle() -> None:
    assert square(0.0, 0.25) == 1.0
    assert square(0.2499, 0.25) == 1.0
    assert square(0.25, 0.25) == -1.0
    assert square(0.9, 0.25) == -1.0


def test_square_limits_give_constants() -> None:
    assert all(square(phase, 0.0) == -1.0 for phase in (0.0, 0.5, 0.99))
    assert all(square(phase, 1.0) == 1.0 for phase in (0.0, 0.5, 0.99))


@pytest.mark.parametrize(
    ("phase", "expected"),
    [(0.0, -1.0), (0.25, 0.0), (0.5, 1.0), (0.75, 0.0)],
)
def test_symmetric_triangle(phase: float, expected: float) -> None:
    assert triangle(phase, 0.5) == pytest.approx(expected)


def test_triangle_symmetry_zero_is_falling_sawtooth() -> None:
    assert triangle(0.0, 0.0) == pytest.approx(1.0)
    assert triangle(0.5, 0.0) == pytest.approx(0.0)
    assert triangle(0.75, 0.0) == pytest.approx(-0.5)


def test_triangle_symmetry_one_is_rising_sawtooth() -> None:
    assert triangle(0.0, 1.0) == pytest.approx(-1.0)
    assert triangle(0.5, 1.0) == pytest.approx(0.0)
    assert triangle(0.75, 1.0) == pytest.approx(0.5)


def test_arbitrary_linear_between_points() -> None:
    phases = (0.0, 90.0, 180.0)
    values = (0.0, 1.0, -1.0)
    assert arbitrary(0.125, phases, values, Interpolation.LINEAR) == pytest.approx(0.5)
    assert arbitrary(0.25, phases, values, Interpolation.LINEAR) == pytest.approx(1.0)
    assert arbitrary(0.375, phases, values, Interpolation.LINEAR) == pytest.approx(0.0)


def test_arbitrary_linear_wraps_through_full_turn() -> None:
    # Last point at 180 degrees (value -1), first at 0 degrees (value 0): at 270 degrees, halfway.
    phases = (0.0, 90.0, 180.0)
    values = (0.0, 1.0, -1.0)
    assert arbitrary(0.75, phases, values, Interpolation.LINEAR) == pytest.approx(-0.5)


def test_arbitrary_linear_before_first_point_wraps_from_last() -> None:
    # Points at 90 (value 1) and 270 (value -1): 0 degrees is halfway from 270 to 90 + 360.
    phases = (90.0, 270.0)
    values = (1.0, -1.0)
    assert arbitrary(0.0, phases, values, Interpolation.LINEAR) == pytest.approx(0.0)


def test_arbitrary_step_holds_each_point() -> None:
    phases = (90.0, 270.0)
    values = (1.0, -1.0)
    assert arbitrary(0.0, phases, values, Interpolation.STEP) == -1.0
    assert arbitrary(0.25, phases, values, Interpolation.STEP) == 1.0
    assert arbitrary(0.5, phases, values, Interpolation.STEP) == 1.0
    assert arbitrary(0.75, phases, values, Interpolation.STEP) == -1.0


@pytest.mark.parametrize("interpolation", list(Interpolation))
def test_arbitrary_single_point_is_constant(interpolation: Interpolation) -> None:
    for phase in (0.0, 0.3, 0.99):
        assert arbitrary(phase, (120.0,), (0.4,), interpolation) == pytest.approx(0.4)

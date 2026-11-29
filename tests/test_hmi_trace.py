import pytest

from virtual_afg_hmi.trace import Trace
from virtual_afg_runner.protocol import SampleBatch


def _batch(first_cycle: int, *channel_1_values: float) -> SampleBatch:
    return SampleBatch(first_cycle, [(value, 0.0, 0.0, -value) for value in channel_1_values])


def test_empty_trace() -> None:
    trace = Trace(0.5, 2.0, 10.0)
    assert trace.end_time == 0.0
    assert trace.series(1) == ([], [])
    assert trace.envelope(1, -1.0, 1.0, 10) == ([], [])


def test_samples_are_placed_at_their_cycle_time() -> None:
    trace = Trace(0.5, 10.0, 10.0)
    trace.add(_batch(1, 1.0, 2.0))
    trace.add(_batch(5, 3.0))  # Cycles 3 and 4 lost.
    assert trace.series(1) == ([0.5, 1.0, 2.5], [1.0, 2.0, 3.0])
    assert trace.series(4) == ([0.5, 1.0, 2.5], [-1.0, -2.0, -3.0])
    assert trace.end_time == 2.5


def test_only_the_last_window_is_kept() -> None:
    trace = Trace(0.5, 1.0, 10.0)
    trace.add(_batch(1, 1.0, 2.0, 3.0, 4.0, 5.0))
    assert trace.series(1) == ([1.5, 2.0, 2.5], [3.0, 4.0, 5.0])


def test_a_wider_window_keeps_the_new_samples_only() -> None:
    trace = Trace(1.0, 1.0, 10.0)
    trace.add(_batch(1, 1.0, 2.0, 3.0))
    trace.window = 4.0
    trace.add(_batch(4, 4.0, 5.0))
    assert trace.series(1) == ([2.0, 3.0, 4.0, 5.0], [2.0, 3.0, 4.0, 5.0])


def test_window_is_clamped_to_its_maximum() -> None:
    trace = Trace(1.0, 50.0, 3.0)
    assert trace.window == 3.0
    trace.window = 100.0
    assert trace.window == 3.0


def test_samples_received_out_of_order_are_dropped() -> None:
    trace = Trace(1.0, 10.0, 10.0)
    trace.add(_batch(3, 3.0, 4.0))
    trace.add(_batch(1, 1.0, 2.0, 3.5, 4.5, 5.0))
    assert trace.series(1) == ([3.0, 4.0, 5.0], [3.0, 4.0, 5.0])


def test_many_drops_keep_the_right_samples() -> None:
    trace = Trace(1.0, 3.0, 10.0)
    for cycle in range(1, 101):
        trace.add(_batch(cycle, float(cycle)))
    assert trace.series(1) == ([97.0, 98.0, 99.0, 100.0], [97.0, 98.0, 99.0, 100.0])


def test_envelope_of_a_small_range_is_the_samples_with_one_on_each_side() -> None:
    trace = Trace(1.0, 100.0, 100.0)
    trace.add(_batch(1, *[float(value) for value in range(1, 11)]))
    assert trace.envelope(1, 4.5, 6.5, 10) == ([4.0, 5.0, 6.0, 7.0], [4.0, 5.0, 6.0, 7.0])


def test_envelope_of_a_large_range_keeps_minimum_and_maximum_in_time_order() -> None:
    trace = Trace(1.0, 100.0, 100.0)
    # A fast square: +1, -1, +1, -1... sampled 40 times.
    trace.add(_batch(1, *[1.0 if cycle % 2 else -1.0 for cycle in range(1, 41)]))
    times, values = trace.envelope(1, 0.0, 41.0, 4)
    assert len(values) == 8
    assert sorted(set(values)) == [-1.0, 1.0]  # The envelope, not a false slow signal.
    assert times == sorted(times)


@pytest.mark.parametrize("channel", [0, 5])
def test_invalid_channel_raises(channel: int) -> None:
    with pytest.raises(ValueError):
        Trace(1.0, 1.0, 1.0).series(channel)

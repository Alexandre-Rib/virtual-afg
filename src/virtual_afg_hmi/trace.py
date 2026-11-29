"""The last seconds of the four outputs received from the runner, ready to be drawn."""

from bisect import bisect_left, bisect_right

from virtual_afg import CHANNEL_COUNT
from virtual_afg_runner.protocol import SampleBatch


class Trace:
    """Keeps the samples of the last `window` seconds of simulated time.

    The time of a sample is its cycle count × cycle_time. A sample not later than the last one kept (a
    datagram received out of order) is dropped, so that the times always increase. The window may change
    at any time (it follows the zoom of the graph); it is clamped to max_window.
    """

    def __init__(self, cycle_time: float, window: float, max_window: float) -> None:
        self._cycle_time = cycle_time
        self._max_window = max_window
        self._window = min(window, max_window)
        # Plain lists and a start index: bisect works on them, and old samples are dropped cheaply.
        self._start = 0
        self._times: list[float] = []
        self._values: list[list[float]] = [[] for _ in range(CHANNEL_COUNT)]

    @property
    def window(self) -> float:
        return self._window

    @window.setter
    def window(self, window: float) -> None:
        self._window = min(window, self._max_window)

    @property
    def end_time(self) -> float:
        """Time of the last sample, or 0 when empty."""
        return self._times[-1] if len(self._times) > self._start else 0.0

    def add(self, batch: SampleBatch) -> None:
        for index, row in enumerate(batch.values):
            time = (batch.first_cycle + index) * self._cycle_time
            if len(self._times) > self._start and time <= self._times[-1]:
                continue
            self._times.append(time)
            for channel_values, value in zip(self._values, row):
                channel_values.append(value)
        self._start = bisect_left(self._times, self.end_time - self._window, lo=self._start)
        if self._start > len(self._times) // 2:
            self._compact()

    def series(self, channel: int) -> tuple[list[float], list[float]]:
        """Times and values of a channel (1 to CHANNEL_COUNT), all the samples kept."""
        return self._times[self._start :], self._channel_values(channel)[self._start :]

    def envelope(self, channel: int, start: float, stop: float, buckets: int) -> tuple[list[float], list[float]]:
        """Times and values of a channel between two times, reduced to about 2 × buckets points.

        One sample on each side of the range is added, so that the line reaches the edges of the view.
        When the range holds more than 2 × buckets samples, it is cut into buckets; each bucket gives its
        minimum and its maximum in their order of time, so that a fast signal shows its envelope instead
        of a false slow signal.
        """
        values = self._channel_values(channel)
        first = max(self._start, bisect_left(self._times, start, lo=self._start) - 1)
        last = min(len(self._times), bisect_right(self._times, stop, lo=first) + 1)
        count = last - first
        if count <= 2 * buckets:
            return self._times[first:last], values[first:last]

        times: list[float] = []
        reduced: list[float] = []
        for bucket in range(buckets):
            low = first + count * bucket // buckets
            high = first + count * (bucket + 1) // buckets
            segment = values[low:high]
            minimum = min(segment)
            maximum = max(segment)
            minimum_index = low + segment.index(minimum)
            maximum_index = low + segment.index(maximum)
            for index in sorted((minimum_index, maximum_index)):
                times.append(self._times[index])
                reduced.append(values[index])
        return times, reduced

    def _channel_values(self, channel: int) -> list[float]:
        if not 1 <= channel <= CHANNEL_COUNT:
            raise ValueError(f"channel must be 1 to {CHANNEL_COUNT}, got {channel!r}")
        return self._values[channel - 1]

    def _compact(self) -> None:
        del self._times[: self._start]
        for channel_values in self._values:
            del channel_values[: self._start]
        self._start = 0

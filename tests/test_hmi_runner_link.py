"""The HMI link driving a real runner process over UDP on localhost."""

import socket
import time

import pytest

from virtual_afg_hmi.runner_link import RunnerLink
from virtual_afg_runner.protocol import SampleBatch

TIMEOUT = 5.0


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def link():
    runner_link = RunnerLink(command_port=_free_udp_port())
    yield runner_link
    runner_link.close()


def _receive_until(link: RunnerLink, condition) -> list[SampleBatch]:
    """Receive batches until one of them meets the condition; fail after TIMEOUT."""
    received: list[SampleBatch] = []
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        batches = link.receive()
        received.extend(batches)
        if any(condition(batch) for batch in batches):
            return received
        time.sleep(0.01)
    pytest.fail(f"condition not met within {TIMEOUT} s, {len(received)} batches received")


def _launch_ready(link: RunnerLink, cycle_time: float) -> None:
    link.launch(cycle_time)
    deadline = time.monotonic() + TIMEOUT
    while not link.is_ready:
        assert time.monotonic() < deadline, "the runner did not announce that it is ready"
        assert link.receive() == []  # The ready batch is empty and dropped.
        time.sleep(0.01)


def _wait_for_exit(link: RunnerLink) -> int:
    deadline = time.monotonic() + TIMEOUT
    while link.exit_code() is None:
        assert time.monotonic() < deadline, "the runner did not exit"
        time.sleep(0.01)
    return link.exit_code()


def test_not_launched(link: RunnerLink) -> None:
    assert not link.is_launched
    assert link.exit_code() is None
    assert link.receive() == []
    with pytest.raises(RuntimeError):
        link.run()


def test_commands_are_refused_until_the_runner_is_ready(link: RunnerLink) -> None:
    link.launch(0.001)
    assert link.is_launched and not link.is_ready
    with pytest.raises(RuntimeError):
        link.run()
    with pytest.raises(RuntimeError):
        link.apply({"channel": 1})
    link.quit()  # Allowed: lost if the runner does not listen yet.


def test_launch_apply_run_and_receive(link: RunnerLink) -> None:
    _launch_ready(link, 0.001)
    link.apply({"channel": 2, "enabled": True, "waveform": "SINE", "frequency": 1.0, "amplitude_pp": 0.0, "offset": 1.5})
    link.run()
    batches = _receive_until(link, lambda batch: any(values[1] == 1.5 for values in batch.values))
    assert all(len(batch.values) == 50 for batch in batches)


def test_quit_ends_the_runner(link: RunnerLink) -> None:
    _launch_ready(link, 0.001)
    link.quit()
    assert _wait_for_exit(link) == 0
    assert not link.is_launched


def test_relaunch_after_quit(link: RunnerLink) -> None:
    _launch_ready(link, 0.001)
    link.quit()
    _wait_for_exit(link)
    assert not link.is_ready
    _launch_ready(link, 0.01)
    link.run()
    batches = _receive_until(link, lambda batch: True)
    assert len(batches[0].values) == 5


def test_close_ends_the_runner(link: RunnerLink) -> None:
    _launch_ready(link, 0.001)
    link.run()
    _receive_until(link, lambda batch: True)
    link.close()
    assert not link.is_launched
    assert link.exit_code() is None


def test_busy_command_port_makes_the_runner_exit_with_an_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as occupant:
        occupant.bind(("127.0.0.1", 0))
        busy_link = RunnerLink(command_port=occupant.getsockname()[1])
        try:
            busy_link.launch(0.001)
            assert _wait_for_exit(busy_link) == 1
        finally:
            busy_link.close()

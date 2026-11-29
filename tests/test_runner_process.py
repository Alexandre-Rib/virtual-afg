"""The runner as a separate process, driven over real UDP sockets on localhost."""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from virtual_afg_runner.protocol import Command, CommandMessage, SampleBatch, decode_samples, encode_command

TIMEOUT = 5.0
SOURCE_DIRECTORY = Path(__file__).resolve().parent.parent / "src"


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def sample_socket():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(TIMEOUT)
        yield receiver


def _start_runner(command_port: int, sample_port: int, *options: str) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "virtual_afg_runner",
            "--cycle-time",
            "0.001",
            "--command-port",
            str(command_port),
            "--sample-port",
            str(sample_port),
            *options,
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "PYTHONPATH": str(SOURCE_DIRECTORY)},
    )


def test_runner_applies_runs_and_quits(sample_socket: socket.socket) -> None:
    command_port = _free_udp_port()
    runner = _start_runner(command_port, sample_socket.getsockname()[1], "--run")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as commands:
            apply = CommandMessage(
                Command.APPLY,
                {"channel": 3, "enabled": True, "waveform": "SINE", "frequency": 1.0, "amplitude_pp": 0.0, "offset": 2.5},
            )
            seen_offset = False
            for _ in range(100):
                commands.sendto(encode_command(apply), ("127.0.0.1", command_port))
                batch = decode_samples(sample_socket.recv(65535))
                if any(values[2] == 2.5 for values in batch.values):
                    seen_offset = True
                    break
            assert seen_offset
            assert len(batch.values) == 50
            commands.sendto(encode_command(CommandMessage(Command.QUIT)), ("127.0.0.1", command_port))
        assert runner.wait(TIMEOUT) == 0
    finally:
        runner.kill()


def test_runner_exits_when_stdin_closes(sample_socket: socket.socket) -> None:
    runner = _start_runner(_free_udp_port(), sample_socket.getsockname()[1], "--run", "--watch-stdin")
    try:
        assert decode_samples(sample_socket.recv(65535)) == SampleBatch(0, [])  # Ready.
        assert decode_samples(sample_socket.recv(65535)).values  # Running.
        runner.stdin.close()
        assert runner.wait(TIMEOUT) == 0
    finally:
        runner.kill()

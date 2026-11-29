"""Link from the HMI to the runner: launches it as a separate process and talks to it over UDP."""

import os
import socket
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import virtual_afg_runner
from virtual_afg_runner.protocol import (
    DEFAULT_COMMAND_PORT,
    HOST,
    MAX_DATAGRAM_SIZE,
    Command,
    CommandMessage,
    ProtocolError,
    SampleBatch,
    decode_samples,
    encode_command,
)

# Time left to the runner to exit by itself when the link is closed, in seconds.
CLOSE_TIMEOUT = 1.0

# Directory holding the runner package: given to the child process, so that it runs the same code.
_RUNNER_SOURCE_DIRECTORY = Path(virtual_afg_runner.__file__).resolve().parent.parent


class RunnerLink:
    """Launches the runner, sends it commands and receives its sample batches.

    The runner gets a pipe on its standard input and the --watch-stdin option: it exits when the HMI closes
    the link or dies. The HMI receives the samples on a port chosen by the system, given to the runner.

    A command sent before the runner listens would be lost: run, stop and apply are refused until the
    runner is ready, which receive() learns from its first batch (an empty one, sent once it listens).
    """

    def __init__(self, command_port: int = DEFAULT_COMMAND_PORT) -> None:
        self._command_port = command_port
        self._process: subprocess.Popen[bytes] | None = None
        self._command_socket: socket.socket | None = None
        self._sample_socket: socket.socket | None = None
        self._is_ready = False

    @property
    def is_launched(self) -> bool:
        """True from launch() until the runner process ends."""
        return self._process is not None and self._process.poll() is None

    @property
    def is_ready(self) -> bool:
        """True once the runner has announced that it listens, as long as it runs."""
        return self._is_ready and self.is_launched

    def exit_code(self) -> int | None:
        """Exit code of the runner once its process has ended; None while it runs or before any launch."""
        return self._process.poll() if self._process is not None else None

    def launch(self, cycle_time: float) -> None:
        """Start the runner, stopped. A previous runner, if any, is closed first."""
        self.close()
        sample_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sample_socket.bind((HOST, 0))
        sample_socket.setblocking(False)
        python_path = os.pathsep.join(filter(None, [str(_RUNNER_SOURCE_DIRECTORY), os.environ.get("PYTHONPATH")]))
        self._process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "virtual_afg_runner",
                "--cycle-time",
                repr(cycle_time),
                "--command-port",
                str(self._command_port),
                "--sample-port",
                str(sample_socket.getsockname()[1]),
                "--watch-stdin",
            ],
            stdin=subprocess.PIPE,
            env={**os.environ, "PYTHONPATH": python_path},
        )
        self._sample_socket = sample_socket
        self._command_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._is_ready = False

    def run(self) -> None:
        self._send(CommandMessage(Command.RUN))

    def stop(self) -> None:
        self._send(CommandMessage(Command.STOP))

    def quit(self) -> None:
        """Ask the runner to quit; allowed before it is ready (the request is then lost if it does not listen yet)."""
        self._send(CommandMessage(Command.QUIT), needs_ready=False)

    def apply(self, inputs: Mapping[str, Any]) -> None:
        self._send(CommandMessage(Command.APPLY, inputs))

    def receive(self) -> list[SampleBatch]:
        """Return the sample batches received so far, without waiting. Invalid and empty batches are dropped."""
        batches: list[SampleBatch] = []
        if self._sample_socket is None:
            return batches
        while True:
            try:
                data = self._sample_socket.recv(MAX_DATAGRAM_SIZE)
            except (BlockingIOError, ConnectionResetError):
                return batches
            try:
                batch = decode_samples(data)
            except ProtocolError:
                continue
            self._is_ready = True
            if batch.values:
                batches.append(batch)

    def close(self) -> None:
        """Ask the runner to quit, close its standard input, wait for it a little, then kill it if needed."""
        process = self._process
        if process is not None:
            if process.poll() is None:
                self.quit()
            if process.stdin is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass
            try:
                process.wait(CLOSE_TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for open_socket in (self._command_socket, self._sample_socket):
            if open_socket is not None:
                open_socket.close()
        self._process = self._command_socket = self._sample_socket = None
        self._is_ready = False

    def _send(self, message: CommandMessage, needs_ready: bool = True) -> None:
        if not self.is_launched or self._command_socket is None:
            raise RuntimeError("the runner is not launched")
        if needs_ready and not self._is_ready:
            raise RuntimeError("the runner is not ready yet")
        self._command_socket.sendto(encode_command(message), (HOST, self._command_port))

"""Start the runner: python -m virtual_afg_runner [--cycle-time 0.001] [--command-port 50001] [--sample-port 50002]
[--watch-stdin] [--run]

The runner listens for commands on 127.0.0.1:command-port and sends the sample batches to
127.0.0.1:sample-port. Once it listens, it sends an empty batch to announce that it is ready. It starts
stopped, unless --run is given.
"""

import argparse
import os
import socket
import sys
import threading
import time
from collections.abc import Sequence

from virtual_afg import FunctionGenerator
from virtual_afg_runner.protocol import (
    DEFAULT_COMMAND_PORT,
    DEFAULT_SAMPLE_PORT,
    HOST,
    MAX_DATAGRAM_SIZE,
    Command,
    CommandMessage,
    SampleBatch,
    encode_samples,
)
from virtual_afg_runner.runner import Runner, batch_cycles_for, run_loop


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m virtual_afg_runner", description="Run the virtual AFG paced by the wall clock, driven over UDP.")
    parser.add_argument("--cycle-time", type=float, default=0.001, help="cycle time in seconds (default: 0.001)")
    parser.add_argument("--command-port", type=int, default=DEFAULT_COMMAND_PORT)
    parser.add_argument("--sample-port", type=int, default=DEFAULT_SAMPLE_PORT)
    parser.add_argument(
        "--watch-stdin", action="store_true", help="exit when the standard input reaches its end (parent gone)"
    )
    parser.add_argument("--run", action="store_true", help="start running at once")
    options = parser.parse_args(arguments)
    try:
        generator = FunctionGenerator(options.cycle_time)
    except ValueError as error:
        parser.error(str(error))

    # Two sockets: on Windows, sending to a port nobody listens to can make the next receive on the
    # same socket fail with ConnectionResetError.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as command_socket, socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM
    ) as sample_socket:
        try:
            command_socket.bind((HOST, options.command_port))
        except OSError as error:
            parser.exit(
                1,
                f"runner: cannot listen on {HOST}:{options.command_port} ({error}); the port may be used by "
                "another process: choose another one with --command-port.\n",
            )
        sample_address = (HOST, options.sample_port)
        exit_requested = threading.Event()
        if options.watch_stdin:
            threading.Thread(target=_wait_for_end_of_input, args=(exit_requested,), daemon=True).start()

        def receive(timeout: float) -> list[bytes]:
            return _receive(command_socket, timeout)

        def send(batch: SampleBatch) -> None:
            try:
                sample_socket.sendto(encode_samples(batch), sample_address)
            except OSError:
                pass  # Nobody listening, or a transient error: a lost batch only leaves a gap.

        runner = Runner(generator, batch_cycles_for(generator.cycle_time))
        if options.run:
            runner.handle(CommandMessage(Command.RUN))
        send(SampleBatch(runner.cycle_count, []))  # Ready: commands are now received.
        print(
            f"runner: cycle time {generator.cycle_time} s, commands on {HOST}:{options.command_port}, "
            f"samples to {HOST}:{options.sample_port}",
            file=sys.stderr,
        )
        run_loop(runner, generator.cycle_time, receive, send, time.perf_counter, time.sleep, exit_requested.is_set)


def _receive(command_socket: socket.socket, timeout: float) -> list[bytes]:
    """Wait up to timeout seconds for a first datagram, then take all those already received."""
    datagrams = []
    if timeout > 0.0:
        command_socket.settimeout(timeout)
    else:
        command_socket.setblocking(False)
    while True:
        try:
            data, _ = command_socket.recvfrom(MAX_DATAGRAM_SIZE)
        except (BlockingIOError, socket.timeout, ConnectionResetError):
            return datagrams
        datagrams.append(data)
        command_socket.setblocking(False)


def _wait_for_end_of_input(exit_requested: threading.Event) -> None:
    """Read the standard input until its end, then request the exit: the parent process closed it or died."""
    stream = sys.stdin.buffer if sys.stdin is not None else None
    if stream is not None:
        while stream.read(4096):
            pass
    exit_requested.set()


if __name__ == "__main__":
    main()
    # Exit at once: a normal interpreter shutdown can crash while the stdin thread still blocks in its read.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)

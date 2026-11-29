"""Messages exchanged with the runner: one UTF-8 JSON object per UDP datagram.

Commands are sent to the runner; sample batches are sent by the runner. Any client may use this module.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from virtual_afg import CHANNEL_COUNT, POINT_CAPACITY

# Address of the runner and its clients, and the default ports.
HOST = "127.0.0.1"
DEFAULT_COMMAND_PORT = 50001
DEFAULT_SAMPLE_PORT = 50002

# Largest datagram that UDP can carry.
MAX_DATAGRAM_SIZE = 65535

# Core inputs that an apply command may write (every input except `apply` itself).
APPLICABLE_INPUTS = frozenset(
    {
        "channel",
        "enabled",
        "waveform",
        "frequency",
        "amplitude_pp",
        "offset",
        "phase",
        "duty_cycle",
        "symmetry",
        "interpolation",
        "point_count",
        "point_phases",
        "point_values",
    }
)
_POINT_INPUTS = ("point_phases", "point_values")

# Largest number of cycles in one sample batch: keeps a datagram far below the 64 KB UDP limit.
MAX_BATCH_CYCLES = 500


class ProtocolError(ValueError):
    """A datagram that is not a valid message."""


class Command(Enum):
    RUN = "run"
    STOP = "stop"
    QUIT = "quit"
    APPLY = "apply"


@dataclass(frozen=True)
class CommandMessage:
    """A command; `inputs` holds the core inputs to write, for APPLY only (empty otherwise)."""

    command: Command
    inputs: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SampleBatch:
    """Outputs of consecutive cycles. `first_cycle` is the cycle count at the end of the first one.

    The time of values[i] is (first_cycle + i) × cycle_time.
    """

    first_cycle: int
    values: Sequence[Sequence[float]]


def encode_command(message: CommandMessage) -> bytes:
    payload: dict[str, Any] = {"command": message.command.value}
    if message.command is Command.APPLY:
        payload["inputs"] = dict(message.inputs)
    return json.dumps(payload).encode("utf-8")


def decode_command(data: bytes) -> CommandMessage:
    """Decode a command, or raise ProtocolError.

    The input values are not checked against their domain: the core does it on the apply edge. Only the
    shape is checked: known input names, and point arrays given as lists of at most POINT_CAPACITY cells.
    """
    payload = _decode_object(data)
    try:
        command = Command(payload.get("command"))
    except (ValueError, TypeError):
        raise ProtocolError(f"unknown command: {payload.get('command')!r}") from None

    expected_keys = {"command", "inputs"} if command is Command.APPLY else {"command"}
    if set(payload) != expected_keys:
        raise ProtocolError(f"command {command.value!r} expects the keys {sorted(expected_keys)}, got {sorted(payload)}")
    if command is not Command.APPLY:
        return CommandMessage(command)

    inputs = payload["inputs"]
    if not isinstance(inputs, dict):
        raise ProtocolError("inputs must be an object")
    unknown = set(inputs) - APPLICABLE_INPUTS
    if unknown:
        raise ProtocolError(f"unknown inputs: {sorted(unknown)}")
    for name in _POINT_INPUTS:
        if name in inputs and not (isinstance(inputs[name], list) and len(inputs[name]) <= POINT_CAPACITY):
            raise ProtocolError(f"{name} must be a list of at most {POINT_CAPACITY} cells")
    return CommandMessage(command, inputs)


def encode_samples(batch: SampleBatch) -> bytes:
    payload = {"first_cycle": batch.first_cycle, "values": [list(values) for values in batch.values]}
    return json.dumps(payload).encode("utf-8")


def decode_samples(data: bytes) -> SampleBatch:
    """Decode a sample batch, or raise ProtocolError."""
    payload = _decode_object(data)
    if set(payload) != {"first_cycle", "values"}:
        raise ProtocolError(f"a sample batch expects the keys first_cycle and values, got {sorted(payload)}")
    first_cycle = payload["first_cycle"]
    values = payload["values"]
    if type(first_cycle) is not int or not isinstance(values, list):
        raise ProtocolError("first_cycle must be an integer and values a list")
    for row in values:
        if not (
            isinstance(row, list)
            and len(row) == CHANNEL_COUNT
            and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in row)
        ):
            raise ProtocolError(f"each row of values must hold {CHANNEL_COUNT} numbers, got {row!r}")
    return SampleBatch(first_cycle, [tuple(float(value) for value in row) for row in values])


def _decode_object(data: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise ProtocolError(f"not a UTF-8 JSON document: {error}") from None
    if not isinstance(payload, dict):
        raise ProtocolError("a message must be a JSON object")
    return payload

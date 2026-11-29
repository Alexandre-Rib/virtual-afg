import json

import pytest

from virtual_afg import POINT_CAPACITY, FunctionGenerator
from virtual_afg_runner.protocol import (
    APPLICABLE_INPUTS,
    Command,
    CommandMessage,
    ProtocolError,
    SampleBatch,
    decode_command,
    decode_samples,
    encode_command,
    encode_samples,
)


def _encode(payload: object) -> bytes:
    return json.dumps(payload).encode("utf-8")


def test_applicable_inputs_are_core_inputs_except_apply() -> None:
    generator = FunctionGenerator(0.001)
    assert all(hasattr(generator, name) for name in APPLICABLE_INPUTS)
    assert "apply" not in APPLICABLE_INPUTS


@pytest.mark.parametrize("command", [Command.RUN, Command.STOP, Command.QUIT])
def test_simple_command_round_trip(command: Command) -> None:
    data = encode_command(CommandMessage(command))
    assert json.loads(data) == {"command": command.value}
    assert decode_command(data) == CommandMessage(command)


def test_apply_round_trip() -> None:
    inputs = {"channel": 2, "enabled": True, "waveform": "SINE", "frequency": 50.0, "point_phases": [0.0, 90.0]}
    assert decode_command(encode_command(CommandMessage(Command.APPLY, inputs))) == CommandMessage(Command.APPLY, inputs)


def test_apply_values_are_not_checked_against_their_domain() -> None:
    message = decode_command(_encode({"command": "apply", "inputs": {"channel": 9, "frequency": -1.0}}))
    assert message.inputs == {"channel": 9, "frequency": -1.0}


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfe",
        b"not json",
        _encode([1, 2]),
        _encode({"command": "jump"}),
        _encode({"command": 3}),
        _encode({}),
        _encode({"command": "run", "inputs": {}}),
        _encode({"command": "apply"}),
        _encode({"command": "apply", "inputs": [1]}),
        _encode({"command": "apply", "inputs": {"apply": True}}),
        _encode({"command": "apply", "inputs": {"colour": "red"}}),
        _encode({"command": "apply", "inputs": {"point_phases": 3.0}}),
        _encode({"command": "apply", "inputs": {"point_values": [0.0] * (POINT_CAPACITY + 1)}}),
    ],
)
def test_invalid_command_raises(data: bytes) -> None:
    with pytest.raises(ProtocolError):
        decode_command(data)


def test_samples_round_trip() -> None:
    batch = SampleBatch(12, [(0.0, 0.5, -1.0, 2.0), (0.25, 0.0, 0.0, 0.0)])
    data = encode_samples(batch)
    assert json.loads(data) == {"first_cycle": 12, "values": [[0.0, 0.5, -1.0, 2.0], [0.25, 0.0, 0.0, 0.0]]}
    assert decode_samples(data) == batch


@pytest.mark.parametrize(
    "payload",
    [
        {"first_cycle": 1},
        {"first_cycle": 1.0, "values": []},
        {"first_cycle": 1, "values": {}},
        {"first_cycle": 1, "values": [[0.0, 0.0, 0.0]]},
        {"first_cycle": 1, "values": [[0.0, 0.0, 0.0, "x"]]},
        {"first_cycle": 1, "values": [[0.0, 0.0, 0.0, True]]},
        {"first_cycle": 1, "values": [], "extra": 0},
    ],
)
def test_invalid_samples_raise(payload: object) -> None:
    with pytest.raises(ProtocolError):
        decode_samples(_encode(payload))

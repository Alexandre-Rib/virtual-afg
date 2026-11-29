# virtual_afg

Virtual AFG (Arbitrary Function Generator): the computation core of a four-channel function generator producing sine, square (PWM, Pulse Width Modulation), triangle and periodic point-cloud signals.

The core is **cycle-based and deterministic**: it never reads a wall clock. Its only parameter is the cycle time, given when it is created; each call to `do_cycle()` advances the simulated time by exactly one cycle. The display is a separate concern and is not part of this package.

Requires Python 3.10 or later. No runtime dependency.

## Usage

```python
from virtual_afg import FunctionGenerator

generator = FunctionGenerator(cycle_time=0.001)   # seconds; ValueError if not a finite, positive number
generator.channel = 1
generator.enabled = True
generator.waveform = "SINE"
generator.frequency = 50.0
generator.amplitude_pp = 2.0
generator.apply = True                            # a rising edge applies the inputs to the selected channel
generator.do_cycle()
print(generator.channel_1)
```

## Inputs

The caller writes the inputs as attributes. They are only read on a **rising edge** of `apply`, which overwrites the configuration of the selected channel; the other channels keep theirs. If one of the inputs used by the selected waveform is out of domain (`nan` included), the edge is ignored and the previous configuration is kept. Inputs of other waveforms are neither checked nor kept.

| Input | Type | Domain | Used by | Initial value |
|---|---|---|---|---|
| `channel` | int | 1 to 4 | all | 1 |
| `apply` | bool | rising edge | all | False |
| `enabled` | bool | | all | False |
| `waveform` | str | `SINE`, `SQUARE`, `TRIANGLE`, `ARBITRARY` | all | `SINE` |
| `frequency` | float | > 0, hertz | all | 1.0 |
| `amplitude_pp` | float | >= 0, peak to peak | all | 0.0 |
| `offset` | float | finite | all | 0.0 |
| `phase` | float | [0, 360[, degrees | all | 0.0 |
| `duty_cycle` | float | [0, 1] | `SQUARE` | 0.5 |
| `symmetry` | float | [0, 1] | `TRIANGLE` | 0.5 |
| `interpolation` | str | `LINEAR`, `STEP` | `ARBITRARY` | `LINEAR` |
| `point_count` | int | 1 to 128 | `ARBITRARY` | 1 |
| `point_phases[0..127]` | float | [0, 360[, degrees, strictly increasing over the used points | `ARBITRARY` | 0.0 |
| `point_values[0..127]` | float | [-1, 1] | `ARBITRARY` | 0.0 |

`channel` and `point_count` must be integers: `2.0` is out of domain. The initial value of `apply` is false, so `apply` set to true at the first cycle is an edge.

## Outputs

`channel_1` to `channel_4` (float), read after `do_cycle()`: they are the values at the end of that cycle.

- A channel never configured, or configured with `enabled` false, outputs 0.
- Otherwise: `offset + amplitude_pp / 2 × w((frequency × t + phase / 360) mod 1)`, where `t` is the simulated time at the end of the cycle (`generator.time`), common to all channels.

## Waveforms

With the normalized phase `x` in [0, 1[:

- `SINE`: `sin(2πx)`, starts at 0 and rises.
- `SQUARE`: +1 while `x < duty_cycle`, -1 afterwards.
- `TRIANGLE`: rises from -1 to +1 on [0, `symmetry`[, then falls back to -1. `symmetry` 0 gives a falling sawtooth, 1 a rising sawtooth.
- `ARBITRARY`: the `point_count` first points (`point_phases[i]`, `point_values[i]`), repeated every period, joined by straight lines (`LINEAR`) or each held until the next one (`STEP`). The signal wraps from the last point to the first one through 360 degrees; one point gives a constant signal.

## Cycle

One call to `do_cycle()`:

1. on a rising edge of `apply`, the configuration of the selected channel is replaced (if the inputs are valid);
2. the simulated time advances by one cycle: `time = cycle count × cycle_time`;
3. the outputs then give the values at the end of the cycle.

The phase of a channel is computed from the common time, never accumulated: every channel behaves as if it had been running since time 0. Two channels at the same frequency are therefore aligned whenever they were configured, and `phase` is a true phase shift between them. In return, a frequency change makes the signal jump to the phase of the new frequency at the current time.

Frequencies above half the cycle frequency (`1 / (2 × cycle_time)`) are accepted: the sampled signal then folds to a lower frequency (aliasing).

## HMI (Human-Machine Interface)

The package `virtual_afg_hmi` is the control panel of the generator, built with Dear PyGui (optional dependency `hmi`). It may import the core, never the runner.

```
.venv\Scripts\python -m pip install -e ".[hmi]"
.venv\Scripts\python -m virtual_afg_hmi
```

One tab per channel holds the settings of that channel; the Apply button sends them all at once. The graph shows the last 2 seconds of the four outputs. Work in progress: the runner is not connected yet, so Apply only shows the inputs that would be sent, and the graph stays empty.

## Developer setup

Create a virtual environment in the repository and install the package in editable mode, with the development dependencies:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

On Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`.

The virtual environment is local to each developer and is not versioned (see `.gitignore`).

## Running the tests

```
.venv\Scripts\python -m pytest
```

The tests live in `tests/` and use pytest.

# virtual_afg

Virtual AFG (Arbitrary Function Generator): the computation core of a four-channel function generator producing sine, square (PWM, Pulse Width Modulation), triangle and periodic point-cloud signals.

The core is **cycle-based and deterministic**: it never reads a wall clock. Its only parameter is the cycle time, given when it is created; each call to `do_cycle()` advances the simulated time by exactly one cycle.

The repository holds three packages:

- `virtual_afg`: the computation core. It imports nothing.
- `virtual_afg_runner`: runs the core paced by the wall clock and drives it over UDP (see [Runner](#runner)). It imports the core only.
- `virtual_afg_hmi`: the control panel, which launches the runner and draws its outputs (see [HMI](#hmi-human-machine-interface)). It may import the core and the runner; the runner never knows the HMI.

Requires Python 3.10 or later. The core and the runner have no dependency; the HMI needs Dear PyGui (optional dependency `hmi`).

## Quick start

Requires Git and Python 3.10 or later; the installation downloads Dear PyGui and pytest.

```
git clone <repository URL>
cd virtual-afg
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,hmi]"
.venv\Scripts\python -m virtual_afg_hmi
```

On Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`. In the window: **Launch runner**, **Run**, then in a channel tab check **Enabled**, choose a waveform and click **Apply**. The runner listens on UDP port 50001, which must be free.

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

The caller writes the inputs as attributes. They are only read on a **rising edge** of `apply`, which overwrites the configuration of the selected channel; the other channels keep theirs. If one of the inputs used by the selected waveform is out of domain (`nan`, infinities and integers beyond the float range included), the edge is ignored and the previous configuration is kept. Inputs of other waveforms are neither checked nor kept.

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

## Runner

The package `virtual_afg_runner` runs the core paced by the wall clock and drives it over UDP on `127.0.0.1`. It never knows the HMI. No dependency besides the core.

```
.venv\Scripts\python -m virtual_afg_runner [--cycle-time 0.001] [--command-port 50001] [--sample-port 50002] [--watch-stdin] [--run]
```

- Once it listens, it sends an empty batch, `{"first_cycle": 0, "values": []}`, to announce that it is ready: a command sent earlier would be lost.
- It starts **stopped**, unless `--run` is given. `stop` freezes the cycle count, `run` resumes from it.
- Pacing: after each cycle the runner sleeps until an absolute deadline. A late cycle is accepted, never caught up: the next deadline is the previous one + `cycle_time` when on time, now + `cycle_time` when late.
- If the command port cannot be opened (used by another process), the runner exits with code 1 and says so on the standard error.
- `--watch-stdin`: the runner exits when its standard input reaches its end. A parent process that launches the runner with a pipe on its standard input thus stops it when it closes the pipe or dies. Without this option the standard input is ignored, so the runner can be launched by hand.

### Protocol

One UTF-8 JSON object per UDP datagram (module `virtual_afg_runner.protocol`, usable by any client). An invalid message is ignored, with a line on the standard error.

Commands, received on `--command-port`:

```json
{"command": "run"}
{"command": "stop"}
{"command": "quit"}
{"command": "apply", "inputs": {"channel": 2, "enabled": true, "waveform": "SINE", "frequency": 50.0, "amplitude_pp": 2.0}}
```

- `inputs` uses the core input names (every input except `apply`); inputs not given keep their previous value. An unknown name makes the message invalid. `point_phases` and `point_values` are lists of at most 128 cells.
- The values are not checked by the runner: the core ignores an out-of-domain apply, as usual.
- An apply takes two cycles: the inputs are written with `apply` true for one cycle, then `apply` is false for the next one (a rising edge). Applies received meanwhile, or while stopped, are queued and handled in their order of arrival.

Sample batches, sent to `--sample-port` while running:

```json
{"first_cycle": 1201, "values": [[0.0, 0.5, 0.0, 0.0], [0.0, 0.52, 0.0, 0.0]]}
```

- Each row holds `channel_1` to `channel_4` at the end of one cycle; the time of row `i` is `(first_cycle + i) × cycle_time`.
- A batch covers 50 ms of simulated time: `round(0.05 / cycle_time)` cycles, from 1 to 500. A `stop` or a `quit` sends the partial batch.
- A lost datagram leaves a gap; the cycle numbers keep the other batches at their right time.

## HMI (Human-Machine Interface)

The package `virtual_afg_hmi` is the control panel of the generator, built with Dear PyGui (optional dependency `hmi`). It may import the core and the runner; the runner never knows the HMI.

```
.venv\Scripts\python -m pip install -e ".[hmi]"
.venv\Scripts\python -m virtual_afg_hmi
```

The top row drives the runner: the cycle time (in milliseconds, fixed while the runner lives), **Launch runner**, **Run**, **Stop** and **Quit runner** (to launch it again with another cycle time). The HMI launches the runner as a separate process, with a pipe on its standard input and `--watch-stdin`: closing the HMI, or a crash of it, stops the runner. The samples arrive on a port chosen by the system; the commands go to port 50001. If that port is taken (for example by the runner of another HMI still open), the status shows "exited (code 1)" and the reason is printed in the terminal that started the HMI.

Run, Stop and Apply are refused until the runner has announced that it is ready. Nothing is applied automatically: a freshly launched runner has every channel off, whatever the tabs show.

One tab per channel holds the settings of that channel; the Apply button sends them all at once. The HMI offers `SINE`, `SQUARE` and `TRIANGLE` for now: the point cloud (`ARBITRARY`) is not offered yet. The graph shows the outputs as received from the runner; a channel is drawn only while it is on, as last applied.

The time axis is relative to the last sample and the axes are never forced: the signal slides through the view, so a zoom (mouse wheel) or a pan (drag) holds while it runs; a double click fits the view to the data. The view starts on the last 2 s. The HMI keeps as much history as the view shows, up to 60 s: after a zoom out, the left part fills as time goes by. When the view holds more samples than pixels, each pixel shows the minimum and the maximum of its samples, so that a fast signal shows its envelope instead of a false slow one. The simulated time of the last sample is shown above the graph. **Pause** freezes the graph (the samples received meanwhile are dropped); zoom and pan still work on the frozen graph.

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

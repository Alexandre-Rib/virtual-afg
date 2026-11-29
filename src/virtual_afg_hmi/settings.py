"""Settings of one channel, as held by the HMI (Human-Machine Interface) until they are applied."""

from dataclasses import dataclass, replace
from typing import Any

from virtual_afg import Waveform

# Waveforms offered by the HMI for now (the point-cloud editor comes later).
SELECTABLE_WAVEFORMS = (Waveform.SINE, Waveform.SQUARE, Waveform.TRIANGLE)


@dataclass(frozen=True)
class ChannelSettings:
    """Settings of one channel. The HMI keeps one instance per channel and sends it on Apply."""

    enabled: bool
    waveform: Waveform
    frequency: float
    amplitude_pp: float
    offset: float
    phase: float
    duty_cycle: float
    symmetry: float

    @classmethod
    def initial(cls) -> "ChannelSettings":
        return cls(
            enabled=False,
            waveform=Waveform.SINE,
            frequency=1.0,
            amplitude_pp=2.0,
            offset=0.0,
            phase=0.0,
            duty_cycle=0.5,
            symmetry=0.5,
        )

    def with_value(self, name: str, value: Any) -> "ChannelSettings":
        """Return a copy with one setting changed."""
        return replace(self, **{name: value})

    def to_inputs(self, channel: int) -> dict[str, Any]:
        """Return the generator inputs to write for this channel, keyed by input name."""
        return {
            "channel": channel,
            "enabled": self.enabled,
            "waveform": self.waveform.value,
            "frequency": self.frequency,
            "amplitude_pp": self.amplitude_pp,
            "offset": self.offset,
            "phase": self.phase,
            "duty_cycle": self.duty_cycle,
            "symmetry": self.symmetry,
        }

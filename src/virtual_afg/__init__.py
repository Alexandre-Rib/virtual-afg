"""Virtual AFG (Arbitrary Function Generator): cycle-based computation core."""

from virtual_afg.channel import POINT_CAPACITY, Channel, ChannelConfiguration
from virtual_afg.generator import CHANNEL_COUNT, FunctionGenerator
from virtual_afg.waveform import Interpolation, Waveform

__all__ = [
    "CHANNEL_COUNT",
    "POINT_CAPACITY",
    "Channel",
    "ChannelConfiguration",
    "FunctionGenerator",
    "Interpolation",
    "Waveform",
]

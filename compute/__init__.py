"""Compute layer - algorithms and pure logic functions."""

from .interpreter import describe_palette
from .color_engine import ColorEngine
from .hue_journey_engine import HueJourneyParams, generate_hue_journey
from .color_kernel import oklch_to_rgb as oklch_to_srgb
from .cluster_engine import cluster_colors, ColorCluster
from .mix_engine import MixMode, mix, mix_strip

__all__ = [
    'describe_palette',
    'ColorEngine',
    'HueJourneyParams',
    'generate_hue_journey',
    'oklch_to_srgb',
    'cluster_colors',
    'ColorCluster',
    'MixMode',
    'mix',
    'mix_strip',
]

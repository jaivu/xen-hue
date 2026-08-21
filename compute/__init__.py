"""Compute layer - algorithms and pure logic functions."""

from .interpreter import describe_palette
from .color_engine import ColorEngine
from .hue_journey_engine import HueJourneyParams, generate_hue_journey
from .shading_ramp import build_render_ramp, render_ramp_from_app
from .color_kernel import oklch_to_rgb as oklch_to_srgb
from .cluster_engine import cluster_colors, ColorCluster
from .mix_engine import MixMode, mix

__all__ = [
    'describe_palette',
    'ColorEngine',
    'HueJourneyParams',
    'generate_hue_journey',
    'build_render_ramp',
    'render_ramp_from_app',
    'oklch_to_srgb',
    'cluster_colors',
    'ColorCluster',
    'MixMode',
    'mix',
]

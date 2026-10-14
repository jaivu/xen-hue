"""Artist lighting setups using the same Kelvin conversion as the Temp slider.

Ambient colors/intensities are artistic choices, not calibrated illuminants.
The third (rim) source is independent of these key/ambient presets.
"""
from .color_kernel import kelvin_to_rgb

LIGHT_PRESETS = [
    ('sun', kelvin_to_rgb(5500, 0.0), 0.7, (0.723, 0.864, 1.0), 0.2, 'Daylight', 'natural', 5500, 0.0),
    ('cloud', kelvin_to_rgb(6500, 0.0), 0.5, (0.826, 0.904, 1.0), 0.35, 'Overcast', 'natural', 6500, 0.0),
    ('moon', kelvin_to_rgb(7000, 0.0), 0.18, (0.662, 0.841, 1.0), 0.08, 'Moonlight', 'natural', 7000, 0.0),
    ('bulb', kelvin_to_rgb(2700, 0.0), 0.6, (1.0, 0.78, 0.55), 0.25, 'Tungsten', 'natural', 2700, 0.0),
    ('softbox', kelvin_to_rgb(5000, 0.0), 0.8, (0.82, 0.87, 0.95), 0.3, 'Softbox', 'studio', 5000, 0.0),
    ('ring', kelvin_to_rgb(5200, 0.0), 0.7, (0.88, 0.91, 0.95), 0.35, 'Ring Light', 'studio', 5200, 0.0),
    ('fluor', kelvin_to_rgb(4500, 0.0), 0.6, (0.82, 0.88, 1.0), 0.25, 'Fluorescent', 'studio', 4500, 0.0),
    ('led', kelvin_to_rgb(5000, 0.0), 0.85, (0.86, 0.89, 0.94), 0.3, 'LED Panel', 'studio', 5000, 0.0),
    ('spot', kelvin_to_rgb(3200, 0.0), 0.9, (0.65, 0.68, 0.76), 0.15, 'Spotlight', 'studio', 3200, 0.0),
    ('hmi', kelvin_to_rgb(5600, 0.0), 0.9, (0.78, 0.86, 1.0), 0.25, 'HMI', 'studio', 5600, 0.0),
]

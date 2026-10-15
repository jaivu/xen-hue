"""Color boundary for palettes whose RGB values are displayed through QColor.

Krita componentsOrdered() only orders native channels: it does not convert a
profile, transfer curve, CMYK or Lab to display RGB. Use the same canvas renderer
as foreground picking before feeding these values to our sRGB palette math.
This follows the plugin's existing display-referred palette convention, rather
than claiming a calibrated spectral or monitor-independent working space.
"""


def display_rgba(color, canvas=None):
    """Return canonical palette RGBA; tuples/lists already use that convention.

    ManagedColor goes through Krita's display conversion, even without a canvas
    (Krita then uses its default renderer). Never relabel native channels as RGB.
    """
    if isinstance(color, (tuple, list)):
        return (*color[:3], color[3] if len(color) > 3 else 1.0)
    if hasattr(color, "colorForCanvas"):
        color = color.colorForCanvas(canvas)
    if not color.isValid():
        raise ValueError("Color could not be converted for the palette")
    return color.getRgbF()

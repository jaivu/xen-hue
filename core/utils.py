from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QLayout

import time
from krita import ManagedColor, Canvas

class Light():
    def __init__(self, color: ManagedColor, intensity: float = 0.1):
        self.__color = color
        self.__intensity = max(0.0, min(1.0, intensity))

    @property
    def color(self) -> ManagedColor:
        return self.__color

    @color.setter
    def color(self, color: ManagedColor):
        self.__color = color

    @property
    def intensity(self) -> float:
        return self.__intensity

    @intensity.setter
    def intensity(self, intensity: float):
        self.__intensity = max(0.0, min(1.0, intensity))

def debounce(s):
    """Decorator ensures function or method can only be called once every `s` seconds."""
    import functools
    import weakref

    def decorate(f):
        last_global = None
        last_by_instance = weakref.WeakKeyDictionary()

        @functools.wraps(f)
        def wrapped(*args, **kwargs):
            nonlocal last_global
            now = time.time()
            if args and hasattr(args[0], "__dict__"):
                inst = args[0]
                prev = last_by_instance.get(inst)
                if prev is None or now - prev >= s:
                    result = f(*args, **kwargs)
                    last_by_instance[inst] = time.time()
                    return result
            else:
                if last_global is None or now - last_global >= s:
                    result = f(*args, **kwargs)
                    last_global = time.time()
                    return result
        return wrapped
    return decorate

def parse_color(array):
    color = ManagedColor(array[0], array[1], array[2])
    color.setComponents([float(x) for x in array[3:]])
    return color

def q_to_managed_color(canvas: Canvas, qcolor: QColor):
    return ManagedColor.fromQColor(qcolor, canvas)

def rgba_to_managed_color(canvas: Canvas, r: float, g: float, b: float, a: float = 1.0):
    """Create a ManagedColor from sRGB floats (0-1) via the verified
    ManagedColor.fromQColor path. Note: Canvas.createColor is NOT part of the
    PyKrita API, so it must never be used to reify a color."""
    return ManagedColor.fromQColor(QColor.fromRgbF(r, g, b, a), canvas)

def managed_to_q_color(canvas: Canvas, managedcolor: ManagedColor):
    return managedcolor.colorForCanvas(canvas)

def copy_managed_color(color: ManagedColor) -> ManagedColor:
    color_model = color.colorModel()
    color_depth = color.colorDepth()
    color_profile = color.colorProfile()

    new = ManagedColor(color_model, color_depth, color_profile)
    # Copy native channels in native order, including alpha and every model
    # channel. Display-order RGBA/BGR conversion corrupts float RGB and CMYK.
    new.setComponents(color.components())
    return new

def get_managed_color_comps(color):
    if isinstance(color, (list, tuple)):
        return tuple(color)
    color_comps = color.componentsOrdered()
    n = len(color_comps)
    if n >= 4:
        return (color_comps[0], color_comps[1], color_comps[2], color_comps[3])
    if n == 3:
        return (color_comps[0], color_comps[1], color_comps[2], 1.0)
    if n == 2:
        return (color_comps[0], color_comps[0], color_comps[0], color_comps[1])
    if n == 1:
        return (color_comps[0], color_comps[0], color_comps[0], 1.0)
    return (0.5, 0.5, 0.5, 1.0)

def set_managed_color_comps(color: ManagedColor, comps: list[float]) -> ManagedColor:
    r, g, b, a = comps
    color.setComponents([b, g, r, a])
    return color

def delete_layout(layout: QLayout):
    while layout.count():
        child = layout.takeAt(0)
        widget = child.widget()
        if widget:
            widget.deleteLater()


def get_color_idx(color: ManagedColor, colors: list[ManagedColor]) -> int:
    for i, stored_color in enumerate(colors):
        r, g, b, a = stored_color.componentsOrdered()
        _r, _g, _b, _a = color.componentsOrdered()

        if (r == _r and g == _g and b == _b and a == _a):
            return i

    return -1

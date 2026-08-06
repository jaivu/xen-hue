from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
from .xen_hue import ZenDocker


DOCKER_ID = "xen_hue"
instance = Krita.instance()

# Newer Krita (>= 5.5) moved the dock position into a nested enum:
# DockWidgetFactoryBase.DockPosition.DockRight. Older versions used the
# flat attribute DockWidgetFactoryBase.DockRight.
try:
    _dock_right = DockWidgetFactoryBase.DockPosition.DockRight
except AttributeError:
    _dock_right = DockWidgetFactoryBase.DockRight

dock_widget_factory = DockWidgetFactory(
    DOCKER_ID, _dock_right, ZenDocker
)

instance.addDockWidgetFactory(dock_widget_factory)
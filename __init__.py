from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
from .xen_hue import ZenDocker
from .xen_ldt_cube import create_ldt_cube_docker


DOCKER_ID = "xen_hue"
DOCKER_ID_LDT = "xen_ldt_cube"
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

ldt_dock_factory = DockWidgetFactory(
    DOCKER_ID_LDT, _dock_right, create_ldt_cube_docker
)

instance.addDockWidgetFactory(dock_widget_factory)
instance.addDockWidgetFactory(ldt_dock_factory)
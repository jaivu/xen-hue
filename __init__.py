from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
from .xen_hue import ZenDocker
from .xen_ldt_cube import create_magic_cube_docker


DOCKER_ID = "xen_hue"
DOCKER_ID_MAGIC_CUBE = "xen_magic_cube"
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

magic_cube_factory = DockWidgetFactory(
    DOCKER_ID_MAGIC_CUBE, _dock_right, create_magic_cube_docker
)

instance.addDockWidgetFactory(dock_widget_factory)
instance.addDockWidgetFactory(magic_cube_factory)
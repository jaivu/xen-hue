from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
from .xen_hue import ZenDocker


DOCKER_ID = "xen_hue"
instance = Krita.instance()
dock_widget_factory = DockWidgetFactory(
    DOCKER_ID, DockWidgetFactoryBase.DockRight, ZenDocker
)

instance.addDockWidgetFactory(dock_widget_factory)

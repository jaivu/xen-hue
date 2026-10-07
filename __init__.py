"""Xen-Hue plugin for Krita.
Main entry point for the Xen-Hue plugin.
Registers docker widgets for the color picker tools.
"""
try:
    from krita import Krita, DockWidgetFactory, DockWidgetFactoryBase
except ImportError:          # imported outside Krita (unit tests / demo)
    Krita = None

if Krita is not None:
    try:
        from .xen_hue import ZenDocker

        # Newer Krita (>= 5.5) moved the dock position into a nested enum:
        # DockWidgetFactoryBase.DockPosition.DockRight. Older versions used the
        # flat attribute DockWidgetFactoryBase.DockRight.
        try:
            dock_right = DockWidgetFactoryBase.DockPosition.DockRight
        except AttributeError:
            dock_right = DockWidgetFactoryBase.DockRight

        # Register main Xen-Hue docker (class directly, like ldt_picker)
        xen_hue_factory = DockWidgetFactory(
            "xen_hue", dock_right, ZenDocker)
        Krita.instance().addDockWidgetFactory(xen_hue_factory)
        print("[Xen-Hue] Registered docker: xen_hue")
    except Exception:
        import traceback
        print("[Xen-Hue] failed to register docker:")
        traceback.print_exc()

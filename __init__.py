"""Xen-Hue plugin for Krita.

Main entry point for the Xen-Hue plugin.
Registers docker widgets for the color picker tools.
"""

# Defer krita imports until actually needed
_KRITA_AVAILABLE = False
_krita = None

def _ensure_krita():
    """Lazily import krita when actually needed."""
    global _krita, _KRITA_AVAILABLE
    if _KRITA_AVAILABLE:
        return _krita
    try:
        from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
        _krita = type('_krita', (), {
            'DockWidgetFactory': DockWidgetFactory,
            'DockWidgetFactoryBase': DockWidgetFactoryBase,
            'Krita': Krita
        })
        _KRITA_AVAILABLE = True
        return _krita
    except ImportError:
        return None

def get_krita():
    """Get krita module if available."""
    return _ensure_krita()


# Main Xen-Hue docker
DOCKER_ID = "xen_hue"

def create_xen_hue_docker():
    """Factory function for Xen-Hue docker (created lazily)."""
    from .xen_hue import ZenDocker
    return ZenDocker

# Auto-register docker when module is imported (if Krita is available)
try:
    from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
    _instance = Krita.instance()
    
    # Newer Krita (>= 5.5) moved the dock position into a nested enum:
    # DockWidgetFactoryBase.DockPosition.DockRight. Older versions used the
    # flat attribute DockWidgetFactoryBase.DockRight.
    try:
        dock_right = DockWidgetFactoryBase.DockPosition.DockRight
    except AttributeError:
        dock_right = DockWidgetFactoryBase.DockRight
    
    # Register main Xen-Hue docker
    from .xen_hue import ZenDocker
    xen_hue_factory = DockWidgetFactory("xen_hue", dock_right, ZenDocker)
    _instance.addDockWidgetFactory(xen_hue_factory)
    print("[Xen-Hue] Registered docker: xen_hue")
    
except Exception as e:
    # Log the error instead of silently passing
    print(f"[Xen-Hue] Docker registration failed: {e}")
    import traceback
    traceback.print_exc()
    # Krita not available at import time; docker registration
    # will happen when the module is loaded inside Krita
    pass

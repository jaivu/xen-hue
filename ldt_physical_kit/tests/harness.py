import sys, types, os
def load():
    pkg = types.ModuleType('compute'); pkg.__path__ = [os.path.join(os.path.dirname(__file__), '..', '..', 'compute')]
    sys.modules['compute'] = pkg
    import compute.color_kernel as K, compute.shading_ramp as SR
    # Load ldt_physical from the main compute folder
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
    import compute.ldt_physical as P
    return K, SR, P
def hex2rgb(h): h=h.lstrip('#'); return tuple(int(h[i:i+2],16)/255 for i in (0,2,4))

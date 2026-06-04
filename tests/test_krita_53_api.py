"""
Test Krita 5.3.1 API — check what methods exist on Canvas.
Paste into Krita Scripter with cursor over canvas.
"""
from krita import Krita
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import QApplication

app = Krita.instance()
doc = app.activeDocument()
view = app.activeWindow().activeView()
canvas = view.canvas()

print(f"[API] Canvas type: {type(canvas).__name__}")
print(f"[API] Canvas methods: {[m for m in dir(canvas) if not m.startswith('_')]}")

# Check what view methods exist
print(f"[API] View type: {type(view).__name__}")

# Check document methods
print(f"[API] Doc type: {type(doc).__name__}")
doc_methods = [m for m in dir(doc) if not m.startswith('_') and 'convert' in m.lower()]
print(f"[API] Doc convert methods: {doc_methods}")

# Try different coordinate mapping approaches
widget = QApplication.widgetAt(QCursor.pos())
print(f"[API] Widget: {type(widget).__name__ if widget else None}")

if widget:
    local = widget.mapFromGlobal(QCursor.pos())
    print(f"[API] Local pos: ({local.x()}, {local.y()})")

    # Try various approaches
    for method_name in ['convertApplicationToDocument', 'convertPixelToDocument', 'documentToPixel']:
        if hasattr(doc, method_name):
            try:
                result = getattr(doc, method_name)(local.x(), local.y())
                print(f"[API] {method_name}({local.x()}, {local.y()}) = {result}")
            except Exception as e:
                print(f"[API] {method_name} failed: {e}")
        else:
            print(f"[API] {method_name}: NOT FOUND")

    # Try view-based mapping
    if hasattr(view, 'mapFromGlobal'):
        vlocal = view.mapFromGlobal(QCursor.pos())
        print(f"[API] View local pos: ({vlocal.x()}, {vlocal.y()})")

# Try reading a known pixel (center of canvas)
cx, cy = doc.width() // 2, doc.height() // 2
print(f"[API] Reading center pixel ({cx}, {cy})...")

try:
    proj = doc.projection()
    data = proj.pixelData(cx, cy, 1, 1)
    if data and len(data) >= 4:
        import struct
        vals = struct.unpack("BBBB", data[:4])
        print(f"[API] Projection center: {vals} (len={len(data)})")
    else:
        print(f"[API] Projection returned: {data}")
except Exception as e:
    print(f"[API] Projection failed: {e}")

try:
    node = doc.activeNode()
    data2 = node.pixelData(cx, cy, 1, 1)
    if data2 and len(data2) >= 4:
        import struct
        vals2 = struct.unpack("BBBB", data2[:4])
        print(f"[API] ActiveNode center: {vals2} (len={len(data2)})")
    else:
        print(f"[API] ActiveNode returned: {data2}")
except Exception as e:
    print(f"[API] ActiveNode failed: {e}")

# Test xen_hue import
try:
    from xen_hue.lib_xen import mix_pigment
    r = mix_pigment((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.5)
    print(f"[API] mix_pigment works: {r}")
except Exception as e:
    print(f"[API] mix_pigment failed: {e}")

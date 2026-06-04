from krita import Krita
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import QApplication

app = Krita.instance()
doc = app.activeDocument()
view = app.activeWindow().activeView()
canvas = view.canvas()

print(f"View type: {type(view).__name__}")
print(f"View methods: {[m for m in dir(view) if not m.startswith('_') and ('pick' in m.lower() or 'pixel' in m.lower() or 'color' in m.lower() or 'canvas' in m.lower())]}")

print(f"\nCanvas.view() type: {type(canvas.view()).__name__}")
print(f"Canvas.view() widget: {type(canvas.view()).__name__}")

# Check if view is a widget
v = canvas.view()
print(f"\nIs QWidget: {hasattr(v, 'mapFromGlobal')}")
print(f"Is QGraphicsView: {hasattr(v, 'mapToScene')}")

if hasattr(v, 'mapToScene'):
    # Try mapping through QGraphicsView
    local = v.mapFromGlobal(QCursor.pos())
    scene = v.mapToScene(local)
    print(f"\nQGraphicsView mapping:")
    print(f"  Local pos: ({local.x()}, {local.y()})")
    print(f"  Scene pos: ({scene.x()}, {scene.y()})")
    print(f"  Doc coords (int): ({int(scene.x())}, {int(scene.y())})")

    # Read pixel at scene coords
    dx, dy = int(scene.x()), int(scene.y())
    if 0 <= dx < doc.width() and 0 <= dy < doc.height():
        node = doc.activeNode()
        data = node.pixelData(dx, dy, 1, 1)
        import struct
        vals = struct.unpack("BBBB", data[:4])
        print(f"  Pixel at ({dx},{dy}): R={vals[2]} G={vals[1]} B={vals[0]} A={vals[3]}")

        # Also try projection
        proj = doc.projection()
        data2 = proj.pixelData(dx, dy, 1, 1)
        vals2 = struct.unpack("BBBB", data2[:4])
        print(f"  Projection at ({dx},{dy}): R={vals2[2]} G={vals2[1]} B={vals2[0]} A={vals2[3]}")
    else:
        print(f"  ({dx},{dy}) is outside document bounds")

# Also check if view has a centralWidget or viewport
print(f"\nView has viewport: {hasattr(v, 'viewport')}")
if hasattr(v, 'viewport'):
    vp = v.viewport()
    print(f"Viewport type: {type(vp).__name__}")

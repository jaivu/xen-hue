from krita import Krita
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import QApplication, QGraphicsView
import sip

app = Krita.instance()
doc = app.activeDocument()
view = app.activeWindow().activeView()
canvas = view.canvas()
v = canvas.view()

# Check ALL methods
all_methods = [m for m in dir(v) if not m.startswith('_')]
print(f"View ALL methods: {all_methods}")

# Check if View wraps a QWidget via sip
try:
    print(f"View sip pointer: {sip.unwrapinstance(v)}")
except Exception:
    print(f"View sip: cannot unwrap")

# Try to find the actual QGraphicsView by searching all widgets
print("\n=== Searching for QGraphicsView widgets ===")
for w in app.topLevelWidgets():
    if isinstance(w, QGraphicsView):
        print(f"Found QGraphicsView: {w}, title: {w.windowTitle()}")
        local = w.mapFromGlobal(QCursor.pos())
        scene = w.mapToScene(local)
        dx, dy = int(scene.x()), int(scene.y())
        print(f"  Scene pos: ({dx}, {dy})")
        if 0 <= dx < doc.width() and 0 <= dy < doc.height():
            node = doc.activeNode()
            data = node.pixelData(dx, dy, 1, 1)
            import struct
            vals = struct.unpack("BBBB", data[:4])
            print(f"  Pixel: R={vals[2]} G={vals[1]} B={vals[0]} A={vals[3]}")

# Also try: find child widgets of the main window
print("\n=== All child QGraphicsView ===")
main_win = app.activeWindow()
if main_win:
    for child in main_win.findChildren(QGraphicsView):
        print(f"Found: {child}, class: {type(child).__name__}")
        local = child.mapFromGlobal(QCursor.pos())
        scene = child.mapToScene(local)
        dx, dy = int(scene.x()), int(scene.y())
        print(f"  Scene pos: ({dx}, {dy})")
        if 0 <= dx < doc.width() and 0 <= dy < doc.height():
            node = doc.activeNode()
            data = node.pixelData(dx, dy, 1, 1)
            import struct
            vals = struct.unpack("BBBB", data[:4])
            print(f"  Pixel: R={vals[2]} G={vals[1]} B={vals[0]} A={vals[3]}")

"""
Manual auto-mix test — paste into Krita Scripter.
"""
import struct

try:
    from PyQt6.QtGui import QCursor
    from PyQt6.QtWidgets import QApplication
except ImportError:
    from PyQt5.QtGui import QCursor
    from PyQt5.QtWidgets import QApplication

from krita import Krita

app = Krita.instance()
doc = app.activeDocument()
if doc is None:
    print("[TEST] No active document!")
else:
    print(f"[TEST] Document: {doc.width()}x{doc.height()}")

    try:
        view = app.activeWindow().activeView()
        canvas = view.canvas()

        # Method 1: QApplication.widgetAt
        widget = QApplication.widgetAt(QCursor.pos())
        print(f"[TEST] Widget under cursor: {widget}")
        print(f"[TEST] Widget class: {type(widget).__name__}")

        if widget is not None:
            local_pos = widget.mapFromGlobal(QCursor.pos())
            print(f"[TEST] Local pos: ({local_pos.x()}, {local_pos.y()})")

            try:
                doc_pos = doc.convertApplicationToDocument(local_pos.x(), local_pos.y())
                dx, dy = int(doc_pos.x()), int(doc_pos.y())
                print(f"[TEST] Doc pos: ({dx}, {dy})")

                # Read projection pixel
                proj = doc.projection()
                data = proj.pixelData(dx, dy, 1, 1)
                if data and len(data) >= 4:
                    b, g, r, a = struct.unpack("BBBB", data[:4])
                    print(f"[TEST] Projection: R={r} G={g} B={b} A={a}")

                # Read active node pixel
                node = doc.activeNode()
                data2 = node.pixelData(dx, dy, 1, 1)
                if data2 and len(data2) >= 4:
                    b2, g2, r2, a2 = struct.unpack("BBBB", data2[:4])
                    print(f"[TEST] ActiveNode: R={r2} G={g2} B={b2} A={a2}")

                # Mix test
                from xen_hue.lib_xen import mix_pigment
                fg = view.foregroundColor()
                fg_color = fg.colorForCanvas(canvas)
                fg_f = (fg_color.redF(), fg_color.greenF(), fg_color.blueF())
                canvas_f = (r/255.0, g/255.0, b/255.0)
                mixed = mix_pigment(fg_f, canvas_f, 0.5)
                print(f"[TEST] FG: ({fg_f[0]:.3f}, {fg_f[1]:.3f}, {fg_f[2]:.3f})")
                print(f"[TEST] Canvas: ({canvas_f[0]:.3f}, {canvas_f[1]:.3f}, {canvas_f[2]:.3f})")
                print(f"[TEST] Mixed: ({mixed[0]:.3f}, {mixed[1]:.3f}, {mixed[2]:.3f})")
                print(f"[TEST] Hex: #{int(mixed[0]*255):02X}{int(mixed[1]*255):02X}{int(mixed[2]*255):02X}")
            except Exception as e:
                print(f"[TEST] convertApplicationToDocument failed: {e}")
        else:
            print("[TEST] No widget under cursor — is cursor over Krita?")

    except Exception as e:
        print(f"[TEST] ERROR: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()

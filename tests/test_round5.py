"""ทดสอบวัตถุลอย (รูป/ข้อความ ย้าย-ย่อขยาย-คัดลอก-ลบ), ลายน้ำ, แก้ข้อความเดิม, ฟอนต์ Prompt
รัน: QT_QPA_PLATFORM=offscreen python tests/test_objects.py <outdir>"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import doctab, objects as objmod, ops
from app.textrender import TextStyle
from app.theme import apply_app_font, stylesheet
from app.viewer import Tool
from tests.make_samples import make_sample

out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/pdfgov_obj")
out.mkdir(parents=True, exist_ok=True)

app = QApplication([])
apply_app_font(app)
app.setStyleSheet(stylesheet())
print("app font:", app.font().family(), "| families has Noto:", "Noto Sans Thai" in __import__("PySide6.QtGui", fromlist=["QFontDatabase"]).QFontDatabase.families())
QMessageBox.information = staticmethod(lambda *a, **k: print("INFO:", a[1:3]))  # type: ignore
QMessageBox.warning = staticmethod(lambda *a, **k: print("WARN:", a[1:3]))  # type: ignore


class FakeDlg:
    class DialogCode:
        Accepted = 1
    next_text = "ข้อความทดสอบ น้ำ ผู้ใหญ่"
    next_deleted = False

    def __init__(self, parent, title, text="", style=None, sub="", deletable=False):
        self._t = FakeDlg.next_text
        self._s = style or TextStyle(size=20, color="#0B7285")
        self.deleted = FakeDlg.next_deleted

    def exec(self): return 1
    def text_value(self): return self._t
    def style_value(self): return self._s


doctab.TextDialog = FakeDlg  # type: ignore
from app.mainwindow import MainWindow  # noqa: E402


def wait(ms=200): QTest.qWait(ms)
def shot(w, n): w.grab().save(str(out / f"{n}.png"))


def cpos(tab, page, x, y) -> QPoint:
    pr = tab.view.page_rects[page]; s = tab.view._scale(page)
    return (pr.topLeft() + QPointF(x * s, y * s)).toPoint()


def drag(tab, p0: QPoint, p1: QPoint, mods=Qt.KeyboardModifier.NoModifier):
    c = tab.view.canvas
    QTest.mousePress(c, Qt.MouseButton.LeftButton, mods, p0)
    steps = 6
    for k in range(1, steps + 1):
        q = QPoint(p0.x() + (p1.x() - p0.x()) * k // steps, p0.y() + (p1.y() - p0.y()) * k // steps)
        ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(q), QPointF(c.mapToGlobal(q)), Qt.MouseButton.NoButton,
                         Qt.MouseButton.LeftButton, mods)
        QApplication.sendEvent(c, ev)
    QTest.mouseRelease(c, Qt.MouseButton.LeftButton, mods, p1)
    wait(80)


# ตัวอย่างเอกสาร + ภาพลายเซ็น
src = make_sample(str(out / "a.pdf"), "Document A", 3)
sig = QImage(300, 120, QImage.Format.Format_ARGB32); sig.fill(Qt.GlobalColor.transparent)
pp = QPainter(sig); pp.setPen(QColor("#1C3FAA")); pp.setFont(app.font()); pp.drawText(10, 80, "Signature ✍"); pp.end()
sig.save(str(out / "sig.png"))

win = MainWindow(); win.resize(1360, 860); win.show(); win.open_files([src]); wait(700)
tab = win.current_tab(); v = tab.view
assert tab and v.page_count == 3


# ── ทดสอบเอียงรูป ──
import math
win.set_tool(Tool.IMAGE)
class FakeSig:
    class DialogCode: Accepted = 1
    chosen = str(out / "sig.png")
    def __init__(self, *a, **k): pass
    def exec(self): return 1
doctab.SignatureDialog = FakeSig  # type: ignore
tab.on_rect(0, QRectF(200, 300, 1, 1)); wait(300)
img = [o for o in tab.model.objects if not o.is_text][0]
cx, cy = img.center()
# 1) ลากจุดหมุน (เหนือขอบบน) ไปทางขวา → เอียง ~90°
rotpt = cpos(tab, 0, cx, img.y - 26 / tab.view._scale(0))
tgt = cpos(tab, 0, cx + 120, cy)
drag(tab, rotpt, tgt)
assert abs(img.angle - 90) < 4, img.angle
print("rotate handle ->", img.angle)
# 2) ลาก + Shift snap 15°
img.angle = 0; tab.view.canvas.update()
rotpt = cpos(tab, 0, cx, img.y - 26 / tab.view._scale(0))
drag(tab, rotpt, cpos(tab, 0, cx + 60, cy - 100), Qt.KeyboardModifier.ShiftModifier)
assert img.angle % 15 == 0 and 15 <= abs(img.angle) <= 45, img.angle
# 3) ปุ่มเอียง/ปรับตรง
img.angle = 0
tab.tilt_object(15); assert img.angle == 15
tab.tilt_object(-45); assert img.angle == -30
tab.tilt_object(None); assert img.angle == 0
# 4) hit-test หลังเอียง 45°: มุมซ้ายบนเดิมพ้นกรอบ, จุดกลางยังโดน
img.angle = 45; tab.view.canvas.update(); wait(50)
r = tab.view._obj_rect(img)
far = QPointF(r.left() + 1, r.top() + 1)           # มุมของกรอบตรงเดิม (หลังหมุน 45° จะอยู่นอกรูป)
assert tab.view._hit_object(far) is None, "มุมกรอบเดิมไม่ควรถูกเลือกหลังเอียง"
assert tab.view._hit_object(r.center()) is img
# 5) ย่อขยายตอนเอียง: จับมุมขวาล่างที่หมุนแล้ว ลากออก → ขนาดโตขึ้น และมุมซ้ายบน (ตรงข้าม) ไม่ขยับ
img.angle = 30; tab.view.canvas.update(); wait(50)
w0, h0 = img.w, img.h
r = tab.view._obj_rect(img)
pts = tab.view._handle_points(r, False, img.angle)
tl_before = tab.view._handle_points(r, False, img.angle)["tl"]
br = pts["br"].toPoint()
drag(tab, br, QPoint(br.x() + 40, br.y() + 40))
r2 = tab.view._obj_rect(img)
tl_after = tab.view._handle_points(r2, False, img.angle)["tl"]
assert img.w > w0, (img.w, w0)
assert (tl_after - tl_before).manhattanLength() < 2.0, (tl_before, tl_after)
print("rotated resize ok", round(w0), "->", round(img.w))
# 6) ฝังลง PDF: กรอบที่ครอบรูปเอียงต้องใหญ่กว่ากรอบเดิม และตำแหน่งตรงกึ่งกลาง
img.angle = 40; img.w, img.h = 160.0, 60.0; img.x, img.y = 200.0, 300.0
doc = pymupdf.open(); doc.insert_pdf(pymupdf.open(src))
objmod.bake(doc[0], img)
infos = doc[0].get_image_info()
assert infos, "ไม่มีรูปถูกฝัง"
bb = infos[-1]["bbox"]
bw, bh_ = bb[2] - bb[0], bb[3] - bb[1]
a = math.radians(40)
ew, eh = 160 * math.cos(a) + 60 * math.sin(a), 160 * math.sin(a) + 60 * math.cos(a)
assert abs(bw - ew) < 2 and abs(bh_ - eh) < 2, (bw, bh_, ew, eh)
assert abs((bb[0] + bb[2]) / 2 - 280) < 1.5 and abs((bb[1] + bb[3]) / 2 - 330) < 1.5
doc.save(str(out / "tilt.pdf"))
pix = pymupdf.open(str(out / "tilt.pdf"))[0].get_pixmap(dpi=100); pix.save(str(out / "tilt.png"))
# 7) บันทึกแบบแก้ไขต่อได้ แล้วเปิดใหม่ มุมยังอยู่
from app import editstate
payload = editstate.pack(b"%PDF", [img], "x")
import io, zipfile, json
meta = json.loads(zipfile.ZipFile(io.BytesIO(payload)).read("meta.json"))
assert meta["objects"][0]["angle"] == 40
print("TILT OK")

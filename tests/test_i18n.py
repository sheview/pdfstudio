"""ตรวจระบบ 2 ภาษา: ทุก tr("…") ต้องมีคำแปล EN และหน้าต่างหลักโหมด EN ต้องไม่มีตัวอักษรไทยเหลือ"""
import ast
import glob
import os
import re
import sys
from pathlib import Path

os.environ["GOVERNIX_LANG"] = "en"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
THAI = re.compile("[฀-๿]")

from app.i18n_en import EN

missing = []
for f in glob.glob(str(root / "app" / "*.py")):
    if f.endswith(("i18n.py", "i18n_en.py")):
        continue
    for n in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and n.args \
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            s = n.args[0].value
            if THAI.search(s) and s not in EN:
                missing.append((os.path.basename(f), n.lineno, s[:40]))
assert not missing, missing
print("all tr() literals have EN:", len(EN))

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QAction
from app import theme
from app.mainwindow import MainWindow

app = QApplication([])
theme.apply_app_font(app) if hasattr(theme, "apply_app_font") else None
w = MainWindow()
w.show()
app.processEvents()
bad = []
for wd in w.findChildren(QWidget):
    for t in (getattr(wd, "text", lambda: "")() if hasattr(wd, "text") else "", wd.toolTip()):
        if isinstance(t, str) and THAI.search(t):
            bad.append((type(wd).__name__, t[:40]))
for a in w.findChildren(QAction):
    for t in (a.text(), a.toolTip()):
        if THAI.search(t):
            bad.append(("QAction", t[:40]))
bad = [b for b in bad if b[1] not in ("ไทย",) and "ภาษา" not in b[1]]   # ชื่อภาษาในเมนูสลับภาษาเป็นภาษาไทยโดยตั้งใจ
assert not bad, bad[:20]
print("EN main window has no Thai text OK")

"""Governix PDF — จุดเริ่มต้นโปรแกรม"""
from __future__ import annotations

import sys


def main() -> int:
    import os

    for name in ("stdout", "stderr"):      # โหมดไม่มีหน้าต่างคอนโซล (.exe) ไลบรารีบางตัวยัง print/log → กันพัง
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from app.config import APP_NAME, APP_VERSION, SETTINGS_ORG, resource_path
    from app.theme import apply_app_font, stylesheet

    if sys.platform == "win32":  # ให้ไอคอนบนแถบงานเป็นของโปรแกรม ไม่ใช่ของ python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Governix.GovernixPDF.App")
        except Exception:
            pass

    import time
    t0 = time.perf_counter()
    from PySide6.QtGui import QGuiApplication
    # จอ Windows ที่ตั้ง scale 125%/150% ให้ Qt ใช้ค่า scale จริง (ไม่ปัดเป็นเลขเต็ม) → ตัวอักษร/ไอคอนคมและขนาดตรงกับระบบ
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(SETTINGS_ORG)
    ico = resource_path("assets", "icon.png")
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    apply_app_font(app)
    app.setStyleSheet(stylesheet())

    from app.mainwindow import MainWindow

    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    win = MainWindow(files)
    win.show()
    _write_diag(app, win, time.perf_counter() - t0)
    return app.exec()


def _write_diag(app, win, secs: float) -> None:
    """บันทึกข้อมูลจอ/ฟอนต์/เวลาเปิดโปรแกรมไว้ที่ %APPDATA%\\Governix\\...\\startup.log ใช้ไล่ปัญหาแสดงผลบนเครื่องผู้ใช้"""
    try:
        from pathlib import Path

        from PySide6 import __version__ as pyside_ver
        from PySide6.QtCore import QStandardPaths
        from PySide6.QtGui import QFontDatabase

        d = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        d.mkdir(parents=True, exist_ok=True)
        scr = win.screen()
        fams = set(QFontDatabase.families())
        lines = [
            f"startup_seconds={secs:.2f}",
            f"pyside={pyside_ver} platform={app.platformName()}",
            f"screen={scr.name()} size={scr.size().width()}x{scr.size().height()} avail={scr.availableGeometry().width()}x{scr.availableGeometry().height()} dpr={scr.devicePixelRatio():.2f} logicalDpi={scr.logicalDotsPerInch():.0f}",
            f"window={win.width()}x{win.height()}",
            f"font={app.font().family()} families={app.font().families()}",
            f"noto_thai_loaded={'Noto Sans Thai' in fams} noto_loaded={'Noto Sans' in fams}",
        ]
        (d / "startup.log").write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())

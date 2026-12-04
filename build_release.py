"""สร้างโปรแกรมติดตั้ง Governix PDF ในคำสั่งเดียว:  python build_release.py

ขั้นตอน: สร้างไอคอน -> สร้าง .exe ด้วย PyInstaller -> สร้าง Setup.exe ด้วย Inno Setup
(ใช้ทั้งบนเครื่องตัวเองและใน GitHub Actions — ชื่อโปรแกรม/เวอร์ชันอ่านจาก app/config.py)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# เครื่อง Windows (เช่น GitHub Actions) ใช้ cp1252 เป็นค่าเริ่มต้น พิมพ์ภาษาไทยแล้วจะ error → บังคับเป็น UTF-8
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ.setdefault("PYTHONUTF8", "1")

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.config import APP_NAME, APP_VERSION, ORG_NAME  # noqa: E402

SLUG = APP_NAME.replace(" ", "")


def run(cmd: list[str]) -> None:
    print(">", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def find_iscc() -> str | None:
    found = shutil.which("ISCC")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        for sub in ("Inno Setup 6", "Programs/Inno Setup 6"):
            cand = Path(base) / sub / "ISCC.exe"
            if cand.exists():
                return str(cand)
    return None


def find_signtool() -> str | None:
    found = shutil.which("signtool")
    if found:
        return found
    base = os.environ.get("ProgramFiles(x86)")
    if base:
        cands = sorted(Path(base, "Windows Kits", "10", "bin").glob("*/x64/signtool.exe"))
        if cands:
            return str(cands[-1])
    return None


def sign(path: Path) -> None:
    """เซ็นไฟล์ด้วยใบรับรอง Code Signing (ถ้าตั้ง CODESIGN_PFX / CODESIGN_PASSWORD ไว้) — ลดคำเตือน Windows SmartScreen"""
    pfx = os.environ.get("CODESIGN_PFX")
    if not pfx or not Path(pfx).exists():
        print(f"(ข้ามการเซ็น {path.name} — ยังไม่ได้ตั้งค่าใบรับรอง Code Signing)")
        return
    tool = find_signtool()
    if not tool:
        raise SystemExit("ไม่พบ signtool.exe (Windows SDK) สำหรับเซ็นไฟล์")
    cmd = [tool, "sign", "/f", pfx, "/fd", "SHA256", "/tr", os.environ.get("CODESIGN_TIMESTAMP", "http://timestamp.digicert.com"),
           "/td", "SHA256", "/d", APP_NAME]
    if os.environ.get("CODESIGN_PASSWORD"):
        cmd += ["/p", os.environ["CODESIGN_PASSWORD"]]
    run(cmd + [str(path)])
    run([tool, "verify", "/pa", str(path)])


def write_version_file() -> Path:
    """ข้อมูลเวอร์ชัน/ผู้พัฒนาที่ฝังในไฟล์ .exe (Publisher, Product) — ช่วยให้ไม่ถูกมองว่าเป็นไฟล์ไม่ทราบที่มา"""
    v = (APP_VERSION.split(".") + ["0", "0", "0"])[:3] + ["0"]
    tup = ", ".join(v)
    txt = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041E04B0', [
      StringStruct('CompanyName', '{ORG_NAME}'),
      StringStruct('FileDescription', '{APP_NAME}'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', '{APP_NAME}'),
      StringStruct('LegalCopyright', 'Copyright (C) 2026 {ORG_NAME}. All rights reserved.'),
      StringStruct('OriginalFilename', '{APP_NAME}.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x041E, 1200])])
  ])
"""
    p = ROOT / "build" / "version_info.txt"
    p.parent.mkdir(exist_ok=True)
    p.write_text(txt, encoding="utf-8")
    return p


def main() -> int:
    sep = os.pathsep
    run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", APP_NAME, "--icon", str(Path("assets") / "icon.ico"), "--version-file", str(write_version_file()), "--noupx",
        "--add-data", f"assets{sep}assets",
        "--collect-all", "qtawesome", "--collect-all", "pymupdf",
        "--collect-all", "pdf2docx", "--collect-all", "segno", "--collect-data", "docx", "--hidden-import", "docx", "--hidden-import", "cv2", "--hidden-import", "fitz",
        "--exclude-module", "tkinter", "--exclude-module", "matplotlib", "--exclude-module", "scipy", "--exclude-module", "onnxruntime", "--exclude-module", "PySide6.QtWebEngineCore",
        "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.Qt3DCore",
        "--exclude-module", "PySide6.QtMultimedia",
        "--exclude-module", "PySide6.QtMultimediaWidgets",
        "--exclude-module", "PySide6.QtQuick",
        "--exclude-module", "PySide6.QtQuickWidgets",
        "--exclude-module", "PySide6.QtQuick3D",
        "--exclude-module", "PySide6.Qt3DCore",
        "--exclude-module", "PySide6.Qt3DRender",
        "--exclude-module", "PySide6.Qt3DInput",
        "--exclude-module", "PySide6.Qt3DLogic",
        "--exclude-module", "PySide6.Qt3DAnimation",
        "--exclude-module", "PySide6.Qt3DExtras",
        "--exclude-module", "PySide6.QtCharts",
        "--exclude-module", "PySide6.QtDataVisualization",
        "--exclude-module", "PySide6.QtSql",
        "--exclude-module", "PySide6.QtTest",
        "--exclude-module", "PySide6.QtDesigner",
        "--exclude-module", "PySide6.QtHelp",
        "--exclude-module", "PySide6.QtSensors",
        "--exclude-module", "PySide6.QtBluetooth",
        "--exclude-module", "PySide6.QtNfc",
        "--exclude-module", "PySide6.QtWebChannel",
        "--exclude-module", "PySide6.QtWebSockets",
        "--exclude-module", "PySide6.QtWebEngineWidgets",
        "--exclude-module", "PySide6.QtWebEngineQuick",
        "--exclude-module", "PySide6.QtPdf",
        "--exclude-module", "PySide6.QtPdfWidgets",
        "--exclude-module", "PySide6.QtRemoteObjects",
        "--exclude-module", "PySide6.QtScxml",
        "--exclude-module", "PySide6.QtSerialPort",
        "--exclude-module", "PySide6.QtPositioning",
        "--exclude-module", "PySide6.QtLocation",
        "--exclude-module", "PySide6.QtTextToSpeech",
        "--exclude-module", "PySide6.QtSpatialAudio",
        "--exclude-module", "PySide6.QtGraphs",
        "--exclude-module", "PySide6.QtHttpServer",
        "main.py",
    ])
    print(f"\nสร้าง dist/{APP_NAME}/{APP_NAME}.exe แล้ว")

    sign(ROOT / "dist" / APP_NAME / f"{APP_NAME}.exe")
    if "--no-installer" in sys.argv:
        return 0
    iscc = find_iscc()
    if not iscc:
        print("ไม่พบ Inno Setup — ติดตั้งจาก https://jrsoftware.org/isinfo.php แล้วรันใหม่ (หรือใช้โฟลเดอร์ dist ได้เลย)")
        return 2
    run([iscc, f"/DAppName={APP_NAME}", f"/DAppVersion={APP_VERSION}", f"/DAppPublisher={ORG_NAME}",
         f"/DAppSlug={SLUG}", "installer.iss"])
    sign(ROOT / "installer" / f"{SLUG}_Setup.exe")
    print(f"\nเสร็จแล้ว: installer/{SLUG}_Setup.exe")
    return 0


if __name__ == "__main__":
    sys.exit(main())

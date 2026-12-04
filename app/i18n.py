"""ระบบ 2 ภาษา (ไทย / English)

- ข้อความในโค้ดเขียนเป็นภาษาไทยแล้วครอบด้วย tr("...")  — โหมดไทยคืนข้อความเดิม โหมด English หาคำแปลจาก i18n_en.EN
- ภาษาที่เลือกเก็บในไฟล์ lang.txt ของผู้ใช้ (ครั้งแรกเลือกตามภาษาของ Windows) เปลี่ยนแล้วต้องเปิดโปรแกรมใหม่
- ตั้งค่าชั่วคราวด้วยตัวแปรสภาพแวดล้อม GOVERNIX_LANG=th|en (ใช้ตอนทดสอบ)
- ข้อความที่มีตัวแปรให้ใช้รูป tr("มี {0} หน้า").format(n)  (ห้ามใช้ f-string ครอบข้อความไทยตรง ๆ)
"""
from __future__ import annotations

import locale
import os
import sys
from pathlib import Path

LANGS = {"th": "ไทย", "en": "English"}


def _config_path() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "Governix" / "GovernixPDF" / "lang.txt"


def _detect() -> str:
    env = os.environ.get("GOVERNIX_LANG", "").lower()
    if env in LANGS:
        return env
    try:
        v = _config_path().read_text(encoding="utf-8").strip().lower()
        if v in LANGS:
            return v
    except OSError:
        pass
    try:
        loc = (locale.getlocale()[0] or os.environ.get("LANG", "") or "").lower()
    except Exception:
        loc = ""
    return "th" if loc.startswith("th") else "en"


LANG = _detect()
_EN: dict[str, str] | None = None


def tr(text: str) -> str:
    """แปลข้อความ (โหมดไทยคืนเดิม)"""
    global _EN
    if LANG == "th":
        return text
    if _EN is None:
        from .i18n_en import EN
        _EN = EN
    return _EN.get(text, text)


def set_lang(lang: str) -> None:
    """บันทึกภาษาที่เลือก (มีผลเมื่อเปิดโปรแกรมใหม่)"""
    if lang not in LANGS:
        return
    p = _config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(lang, encoding="utf-8")


def restart_app() -> None:
    """เปิดโปรแกรมใหม่ตัวเอง (หลังเปลี่ยนภาษา)"""
    from PySide6.QtCore import QProcess

    if getattr(sys, "frozen", False):
        QProcess.startDetached(sys.executable, sys.argv[1:])
    else:
        QProcess.startDetached(sys.executable, sys.argv)

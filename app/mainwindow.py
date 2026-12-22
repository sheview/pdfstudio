"""หน้าต่างหลัก: ริบบิ้นคำสั่ง, แท็บเอกสาร, แถบสถานะ"""
from __future__ import annotations

from .i18n import LANG, LANGS, restart_app, set_lang, tr

import dataclasses
import json
import os
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import ops
from .config import APP_NAME, COPYRIGHT, MAX_RECENT, SETTINGS_APP, SETTINGS_ORG
from .dialogs import MergeDialog, PasswordDialog, ask_password, show_about
from .doctab import DocTab
from .icons import icon
from .model import PdfModel
from .textrender import TextStyle, default_thai_font
from .theme import ACCENT, MUTED
from .viewer import ACTUAL_ZOOM, Tool
from .widgets import OptionsBar, Ribbon, WelcomePage

PDF_FILTER = tr('PDF และรูปภาพ (*.pdf *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp);;PDF (*.pdf);;ทุกไฟล์ (*.*)')
ACCEPT_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


class MainWindow(QMainWindow):
    def __init__(self, files: list[str] | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.setMinimumSize(640, 460)       # จอเล็ก/จอแล็ปท็อปที่ตั้ง scale 125–150% ต้องย่อลงได้
        self._fit_to_screen(1360, 860)
        self.settings = QSettings(SETTINGS_ORG, SETTINGS_APP)

        # สถานะเครื่องมือ
        self.tool = Tool.SELECT
        self.markup_color = QColor(self.settings.value("markup_color", "#FFEB3B"))
        self.line_color = QColor(self.settings.value("line_color", "#E03131"))
        self.pen_color = QColor(self.settings.value("pen_color", "#E03131"))
        self.pen_width = float(self.settings.value("pen_width", 2.5))
        self.text_style = self._load_text_style()
        self.obj_clipboard = None       # วัตถุ (รูป/ข้อความ) ที่คัดลอกไว้ ใช้วางข้ามหน้า/ข้ามไฟล์
        self.doc_actions: list[QAction] = []
        self.tool_actions: dict[Tool, QAction] = {}

        self._build_actions()
        self._build_ui()
        self._build_statusbar()
        self._build_shortcuts()
        self.update_state()
        self.welcome.set_recent(self.recent_files())
        g = self.settings.value("geometry")
        if g:
            self.restoreGeometry(g)
            self._clamp_to_screen()
        if files:
            self.open_files(files)

    def _avail(self):
        scr = self.screen() or QApplication.primaryScreen()
        return scr.availableGeometry()

    def _fit_to_screen(self, w: int, h: int) -> None:
        """ขนาดเริ่มต้นไม่เกิน 92% ของพื้นที่จอที่ใช้ได้ (หลัง scale ของ Windows) และอยู่กลางจอ"""
        a = self._avail()
        w, h = min(w, int(a.width() * 0.92)), min(h, int(a.height() * 0.92))
        self.resize(max(w, 640), max(h, 460))
        self.move(a.x() + (a.width() - self.width()) // 2, a.y() + (a.height() - self.height()) // 2)

    def _clamp_to_screen(self) -> None:
        """ตำแหน่ง/ขนาดที่จำไว้จากครั้งก่อน อาจใหญ่เกินจอปัจจุบัน (ย้ายจอ/เปลี่ยน scale) → ดึงกลับมาให้พอดี"""
        if self.isMaximized() or self.isFullScreen():
            return
        a = self._avail()
        w, h = min(self.width(), a.width()), min(self.height(), a.height())
        x = min(max(self.x(), a.x()), a.right() - w + 1)
        y = min(max(self.y(), a.y()), a.bottom() - h + 1)
        self.setGeometry(x, y, w, h)

    # ───────────────────────── การตั้งค่า ─────────────────────────
    def _load_text_style(self) -> TextStyle:
        try:
            d = json.loads(self.settings.value("text_style", "{}"))
            st = TextStyle(**{k: v for k, v in d.items() if k in {f.name for f in dataclasses.fields(TextStyle)}})
        except Exception:
            st = TextStyle()
        if not st.family:
            st.family = default_thai_font()
        return st

    def text_style_copy(self) -> TextStyle:
        return dataclasses.replace(self.text_style)

    def remember_text_style(self, st: TextStyle) -> None:
        self.text_style = dataclasses.replace(st)
        self.settings.setValue("text_style", json.dumps(dataclasses.asdict(st)))

    def start_dir(self) -> str:
        d = self.settings.value("last_dir", "")
        if d and os.path.isdir(d):
            return d
        docs = Path.home() / "Documents"
        return str(docs if docs.exists() else Path.home())

    def remember_dir(self, path: str) -> None:
        self.settings.setValue("last_dir", str(Path(path).parent))

    def recent_files(self) -> list[str]:
        r = self.settings.value("recent", [])
        if isinstance(r, str):
            r = [r]
        return [p for p in (r or []) if os.path.exists(p)]

    def remember_recent(self, path: str) -> None:
        self.remember_dir(path)
        r = [p for p in self.recent_files() if os.path.normcase(p) != os.path.normcase(path)]
        r.insert(0, path)
        self.settings.setValue("recent", r[:MAX_RECENT])
        self.welcome.set_recent(self.recent_files())

    # ───────────────────────── สร้างคำสั่ง ─────────────────────────
    def _act(self, text: str, ic: str, slot, shortcut=None, tip: str | None = None,
             checkable: bool = False, doc: bool = True, primary: bool = False) -> QAction:
        a = QAction(icon(ic, "white" if primary else "#3A4257", "white" if primary else ACCENT), text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut) if isinstance(shortcut, str) else shortcut)
        sc = a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        a.setToolTip((tip or text) + (f"  ({sc})" if sc else ""))
        a.setCheckable(checkable)
        a.setProperty("primary", primary)
        a.triggered.connect(lambda _=False, f=slot: f())
        self.addAction(a)
        if doc:
            self.doc_actions.append(a)
        return a

    def _tool_act(self, tool: Tool, text: str, ic: str, tip: str, shortcut=None) -> QAction:
        a = self._act(text, ic, lambda t=tool: self.set_tool(t), shortcut, tip, checkable=True)
        self.tool_group.addAction(a)
        self.tool_actions[tool] = a
        return a

    def _build_actions(self) -> None:
        T = self._tab_call
        # ไฟล์
        self.act_open = self._act(tr('เปิดไฟล์'), "folder-open-outline", self.open_dialog, "Ctrl+O", tr('เปิดไฟล์ PDF หรือรูปภาพ'), doc=False)
        self.act_save = self._act(tr('บันทึก'), "content-save-outline", T("save"), "Ctrl+S", tr('บันทึกไฟล์'))
        self.act_save_as = self._act(tr('บันทึกเป็น'), "content-save-edit-outline", T("save_as"), "Ctrl+Shift+S", tr('บันทึกเป็นไฟล์ใหม่ — เลือกชนิดได้: PDF, Word (.docx) หรือรูป JPEG'))
        self.act_close = self._act(tr('ปิดไฟล์'), "close-box-outline", self.close_current, "Ctrl+W", tr('ปิดไฟล์ที่เปิดอยู่'))
        self.act_print = self._act(tr('พิมพ์'), "printer-outline", T("print_"), "Ctrl+P", tr('พิมพ์เอกสาร'))
        self.act_print_sys = self._act(tr('พิมพ์ผ่านระบบ'), "printer-settings", T("print_system"), None, tr('ทางสำรอง: เปิดในโปรแกรมอ่าน PDF ของเครื่องแล้วสั่งพิมพ์จากที่นั่น (ใช้เมื่อพิมพ์จากโปรแกรมนี้ไม่ได้)'))
        self.act_preview = self._act(tr('ตัวอย่างก่อนพิมพ์'), "printer-eye", T("print_preview"), None, tr('ดูตัวอย่างก่อนพิมพ์'))
        _pm = QMenu(self)                      # ปุ่มพิมพ์ปุ่มเดียว — ตัวเลือกอื่นอยู่ในลูกศรเล็กข้างล่าง
        _pm.addAction(self.act_preview)
        _pm.addAction(self.act_print_sys)
        self.act_print.setMenu(_pm)
        self.act_print.setToolTip(tr('พิมพ์เอกสาร  (Ctrl+P) — กดลูกศรเล็กเพื่อดูตัวอย่างก่อนพิมพ์ หรือพิมพ์ผ่านระบบ'))
        self.act_merge = self._act(tr('รวมไฟล์'), "file-document-multiple-outline", self.merge, "Ctrl+M",
                                   tr('รวมหลายไฟล์ PDF เป็นไฟล์เดียว'), doc=False, primary=True)
        self.act_undo = self._act(tr('ย้อนกลับ'), "undo", self.undo, "Ctrl+Z", tr('ย้อนกลับการแก้ไขล่าสุด'))
        self.act_redo = self._act(tr('ทำซ้ำ'), "redo", self.redo, "Ctrl+Y", tr('ทำซ้ำสิ่งที่ย้อนกลับ'))
        # มุมมอง
        self.act_zoom_in = self._act(tr('ซูมเข้า'), "magnify-plus-outline", T("view.zoom_in"), "Ctrl+=", tr('ซูมเข้า'))
        self.act_zoom_out = self._act(tr('ซูมออก'), "magnify-minus-outline", T("view.zoom_out"), "Ctrl+-", tr('ซูมออก'))
        self.act_fit_width = self._act(tr('พอดีกว้าง'), "arrow-expand-horizontal", T("view.fit_width"), "Ctrl+0", tr('ปรับให้พอดีความกว้างหน้าจอ'))
        self.act_fit_page = self._act(tr('พอดีหน้า'), "fit-to-page-outline", T("view.fit_page"), "Ctrl+9", tr('ปรับให้เห็นทั้งหน้า'))
        self.act_actual = self._act(tr('ขนาดจริง'), "numeric-1-box-outline", T("view.actual_size"), "Ctrl+1", tr('แสดงที่ 100%'))
        self.act_find = self._act(tr('ค้นหา'), "text-search", T("open_search"), "Ctrl+F", tr('ค้นหาข้อความในเอกสาร'))
        self.act_thumbs = self._act(tr('ภาพย่อ'), "page-layout-sidebar-left", self.toggle_thumbs, "F4", tr('แสดง/ซ่อนแผงภาพย่อ'), checkable=True)
        self.act_thumbs.setChecked(True)
        # เลือก/คัดลอก
        self.act_copy = self._act(tr('คัดลอก'), "content-copy", self.copy, "Ctrl+C", tr('คัดลอกข้อความ/รูป/กล่องข้อความที่เลือก'))
        self.act_paste = self._act(tr('วาง'), "content-paste", T("paste_object"), "Ctrl+V", tr('วางรูป/ข้อความที่คัดลอกไว้ (วางภาพจากคลิปบอร์ดได้)'))
        self.act_obj_dup = self._act(tr('ทำสำเนา'), "plus-box-multiple-outline", T("duplicate_object"), "Ctrl+D", tr('ทำสำเนารูป/กล่องข้อความที่เลือก'))
        self.act_obj_delete = self._act(tr('ลบ'), "delete-outline", T("delete_object"), None, tr('ลบรูป/กล่องข้อความที่เลือก  (Delete)'))
        self.act_obj_front = self._act(tr('นำมาไว้หน้าสุด'), "arrange-bring-to-front", lambda: self._tab_call("reorder_object")(True), None, tr('นำวัตถุที่เลือกมาไว้ด้านหน้าสุด'))
        self.act_obj_back = self._act(tr('ส่งไปหลังสุด'), "arrange-send-to-back", lambda: self._tab_call("reorder_object")(False), None, tr('ส่งวัตถุที่เลือกไปไว้ด้านหลังสุด'))
        self.act_protect = self._act(tr('ตั้งรหัสผ่าน'), "lock-outline", self.protect, None,
                                     tr('ตั้งรหัสผ่านเปิดไฟล์ (เข้ารหัส AES-256) ให้เอกสารนี้หรือหลายไฟล์'), doc=False)
        self.act_watermark = self._act(tr('ลายน้ำ'), "water-opacity", T("add_watermark"), None, tr('ใส่ลายน้ำข้อความหรือรูปภาพ (ทุกหน้า/บางหน้า)'))
        self.act_present = self._act(tr('นำเสนอ'), "presentation-play", T("present"), "F5", tr('นำเสนอเต็มจอตั้งแต่หน้าแรก — เปลี่ยนหน้าด้วยลูกศร/คลิก มีเอฟเฟกต์เฟดหรือสไลด์'))
        self.act_present_cur = self._act(tr('นำเสนอจากหน้านี้'), "play-circle-outline", lambda: self._tab_call("present")(True), "Shift+F5", tr('เริ่มนำเสนอจากหน้าที่กำลังดูอยู่'))
        self.act_present_set = self._act(tr('ตั้งค่านำเสนอ'), "cog-outline", self.present_settings, None, tr('เลือกเอฟเฟกต์เปลี่ยนหน้า ความเร็ว และเปลี่ยนหน้าอัตโนมัติ'))
        self.act_calc = self._act(tr('เครื่องคิดเลข'), "calculator-variant", self.show_calculator, "Ctrl+Shift+K", tr('เปิดเครื่องคิดเลข (พิมพ์สูตรได้ มี % และ VAT)'), doc=False)
        self.act_installments = self._act(tr('คิดงวดเงิน'), "cash-multiple", self.show_installments, None, tr('คิดเงินแต่ละงวดตาม % ของมูลค่าสัญญา (ดึงตัวเลขจากเอกสารได้)'), doc=False)
        self.act_qr = self._act("QR Code", "qrcode", T("add_qr"), None, tr('สร้าง QR Code จากลิงก์ไฟล์ แล้ววางบนหน้าให้ลูกค้า scan'))
        self.act_img_tilt_l = self._act(tr('เอียงซ้าย'), "rotate-left", lambda: self._with_tab(lambda t: t.tilt_object(-15)), None, tr('เอียงรูปที่เลือกไปทางซ้าย 15° (หรือลากจุดวงกลมเหนือรูป)'))
        self.act_img_tilt_r = self._act(tr('เอียงขวา'), "rotate-right", lambda: self._with_tab(lambda t: t.tilt_object(15)), None, tr('เอียงรูปที่เลือกไปทางขวา 15° (หรือลากจุดวงกลมเหนือรูป)'))
        self.act_img_straight = self._act(tr('ปรับรูปให้ตรง'), "format-align-center", lambda: self._with_tab(lambda t: t.tilt_object(None)), None, tr('ยกเลิกการเอียง กลับเป็นแนวตรง'))
        self.act_img_crop = self._act(tr('ครอปรูป'), "crop", T("crop_object"), None, tr('ตัดส่วนที่ไม่ต้องการของรูปที่เลือกออก'))
        self.act_img_removebg = self._act(tr('ลบพื้นหลัง'), "image-remove", T("remove_bg_object"), None, tr('ทำพื้นหลังของรูปที่เลือกให้โปร่งใส (เหมาะกับลายเซ็น โลโก้ ตราประทับ)'))
        self.act_obj_edit = self._act(tr('แก้ไข'), "pencil-outline", T("edit_object"), "F2", tr('แก้ไขข้อความของกล่องข้อความที่เลือก (ดับเบิลคลิกก็ได้)'))
        self.act_select_all = self._act(tr('เลือกทั้งหน้า'), "select-all", self.select_all, "Ctrl+A", tr('เลือกข้อความทั้งหน้า'))
        self.act_highlight_sel = self._act(tr('ไฮไลต์ข้อความที่เลือก'), "marker", lambda: self._tab_call("apply_markup_to_selection")("highlight"))
        self.act_underline_sel = self._act(tr('ขีดเส้นใต้ข้อความที่เลือก'), "format-underline", lambda: self._tab_call("apply_markup_to_selection")("underline"))
        self.act_strike_sel = self._act(tr('ขีดฆ่าข้อความที่เลือก'), "format-strikethrough", lambda: self._tab_call("apply_markup_to_selection")("strike"))
        # เครื่องมือ
        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)
        self.act_t_select = self._tool_act(Tool.SELECT, tr('เลือก'), "cursor-text", tr('เลือก/คัดลอกข้อความ'), "V")
        self.act_t_hand = self._tool_act(Tool.HAND, tr('เลื่อน'), "hand-back-right-outline", tr('ลากเพื่อเลื่อนหน้า (มือ)'), "H")
        self.act_t_hl = self._tool_act(Tool.HIGHLIGHT, tr('ไฮไลต์'), "marker", tr('ไฮไลต์ข้อความ'), "1")
        self.act_t_ul = self._tool_act(Tool.UNDERLINE, tr('ขีดเส้นใต้'), "format-underline", tr('ขีดเส้นใต้ข้อความ'), "2")
        self.act_t_st = self._tool_act(Tool.STRIKE, tr('ขีดฆ่า'), "format-strikethrough", tr('ขีดฆ่าข้อความ'), "3")
        self.act_t_text = self._tool_act(Tool.TEXT, tr('ใส่ข้อความ'), "format-text-variant", tr('ใส่ข้อความใหม่ลงบนหน้า'), "T")
        self.act_t_img = self._tool_act(Tool.IMAGE, tr('แทรกรูป'), "image-plus-outline", tr('แทรกรูปภาพ/ลายเซ็น'), "I")
        self.act_t_pen = self._tool_act(Tool.PEN, tr('วาดเส้น'), "draw", tr('วาดเส้นอิสระ/เซ็นชื่อ'), "P")
        self.act_t_edit = self._tool_act(Tool.EDIT_TEXT, tr('แก้ข้อความ'), "text-box-edit-outline", tr('แก้ไขข้อความเดิมในเอกสาร'), "E")
        self.act_t_erase = self._tool_act(Tool.ERASE, tr('ลบ/ปิดทับ'), "eraser", tr('ลบเนื้อหาในกรอบ (เทสีพื้นหลัง)'), "X")
        self.act_t_redact = self._tool_act(Tool.REDACT, tr('ปิดลับ'), "card-account-details-star-outline", tr('ลบข้อมูลถาวรและปิดด้วยแถบดำ'), "R")
        self.act_t_select.setChecked(True)
        # หน้า
        self.act_rotate_left = self._act(tr('หมุนซ้าย'), "rotate-left", lambda: self._tab_call("rotate")(-90), "Ctrl+L", tr('หมุนหน้าที่เลือกทวนเข็มนาฬิกา'))
        self.act_rotate_right = self._act(tr('หมุนขวา'), "rotate-right", lambda: self._tab_call("rotate")(90), "Ctrl+R", tr('หมุนหน้าที่เลือกตามเข็มนาฬิกา'))
        self.act_delete = self._act(tr('ลบหน้า'), "delete-outline", T("delete_pages"), "Ctrl+Del", tr('ลบหน้าที่เลือก'))
        self.act_insert_blank = self._act(tr('แทรกหน้าว่าง'), "file-plus-outline", T("insert_blank"), None, tr('แทรกหน้าว่างหลังหน้าที่เลือก'))
        self.act_duplicate = self._act(tr('ทำสำเนาหน้า'), "content-duplicate", T("duplicate"), None, tr('ทำสำเนาหน้าที่เลือก'))
        self.act_move_up = self._act(tr('เลื่อนขึ้น'), "arrow-up-bold-outline", lambda: self._tab_call("move")(-1), None, tr('เลื่อนหน้าที่เลือกขึ้น'))
        self.act_move_down = self._act(tr('เลื่อนลง'), "arrow-down-bold-outline", lambda: self._tab_call("move")(1), None, tr('เลื่อนหน้าที่เลือกลง'))
        self.act_insert_pdf = self._act(tr('แทรกจากไฟล์'), "file-import-outline", T("insert_pdf"), None, tr('แทรกหน้าจากไฟล์ PDF/รูปภาพอื่น'))
        self.act_split = self._act(tr('แยกหน้า'), "file-export-outline", T("split_pages"), None, tr('แยกบางหน้าออกเป็นไฟล์ใหม่'))
        self.act_export_img = self._act(tr('ส่งออกเป็นรูป'), "image-multiple-outline", T("export_images"), None, tr('ส่งออกหน้าเป็นไฟล์รูปภาพ'))
        self.act_about = self._act(tr('เกี่ยวกับ'), "information-outline", lambda: show_about(self), None, tr('เกี่ยวกับโปรแกรม'), doc=False)

    def _tab_call(self, name: str):
        """คืนฟังก์ชันที่เรียกเมธอดของแท็บปัจจุบัน (รองรับ 'view.xxx')"""
        def run(*args):
            tab = self.current_tab()
            if tab is None:
                return None
            obj = tab
            for part in name.split("."):
                obj = getattr(obj, part)
            return obj(*args)
        return run

    # ───────────────────────── สร้างหน้าจอ ─────────────────────────
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.ribbon = Ribbon()
        A = self
        L = lambda act: ("low", act)      # เมนูรอง: จอแคบจะย้ายเข้าปุ่ม "เพิ่มเติม"
        self.ribbon.add_tab(tr('หน้าแรก'), [
            (tr('ไฟล์'), [A.act_open, A.act_save, L(A.act_save_as), L(A.act_close)]),
            (tr('พิมพ์'), [A.act_print]),
            (tr('รวม'), [A.act_merge]),
            (tr('ความปลอดภัย'), [A.act_protect]),
            (tr('นำเสนอ'), [A.act_present, L(A.act_present_cur), L(A.act_present_set)]),
            (tr('คำนวณ'), [A.act_calc, L(A.act_installments)]),
            (tr('ประวัติ'), [A.act_undo, A.act_redo]),
            (tr('มุมมอง'), [L(A.act_zoom_in), L(A.act_zoom_out), A.act_fit_width, L(A.act_fit_page), A.act_find, L(A.act_thumbs)]),
        ])
        self.ribbon.add_tab(tr('แก้ไข'), [
            (tr('เครื่องมือ'), [A.act_t_select, A.act_t_hand]),
            (tr('มาร์กอัป'), [A.act_t_hl, L(A.act_t_ul), L(A.act_t_st)]),
            (tr('แทรก'), [A.act_t_text, A.act_t_img, A.act_t_pen, L(A.act_watermark), L(A.act_qr)]),
            (tr('วัตถุที่เลือก'), [A.act_obj_edit, A.act_img_tilt_l, A.act_img_tilt_r, L(A.act_img_straight), L(A.act_img_crop), L(A.act_img_removebg), A.act_copy, A.act_paste, L(A.act_obj_dup), A.act_obj_delete]),
            (tr('แก้ไข / ลบ'), [A.act_t_edit, A.act_t_erase, L(A.act_t_redact)]),
            (tr('ประวัติ'), [A.act_undo, A.act_redo]),
        ])
        self.ribbon.add_tab(tr('จัดการหน้า'), [
            (tr('หมุน'), [A.act_rotate_left, A.act_rotate_right]),
            (tr('จัดหน้า'), [L(A.act_insert_blank), L(A.act_duplicate), A.act_delete, L(A.act_move_up), L(A.act_move_down)]),
            (tr('ไฟล์อื่น'), [A.act_insert_pdf, L(A.act_split), L(A.act_export_img)]),
            (tr('รวม'), [A.act_merge]),
        ])
        about = QToolButton()
        about.setDefaultAction(self.act_about)
        about.setIconSize(QSize(22, 22))
        self.ribbon.top_right.addWidget(about)
        lang_btn = QToolButton()
        lang_btn.setText(LANG.upper())
        lang_btn.setToolTip(tr('ภาษา / Language'))
        lang_btn.setPopupMode(QToolButton.InstantPopup)
        lang_menu = QMenu(lang_btn)
        for code, label in LANGS.items():
            a = lang_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(code == LANG)
            a.triggered.connect(lambda _=False, c=code: self._change_language(c))
        lang_btn.setMenu(lang_menu)
        self.ribbon.top_right.addWidget(lang_btn)
        lay.addWidget(self.ribbon)

        self.options = OptionsBar()
        self.options.markup.set_color(self.markup_color)
        self.options.line.set_color(self.line_color)
        self.options.pen.set_color(self.pen_color)
        self.options.width.setValue(self.pen_width)
        self.options.markupColorChanged.connect(lambda c: self._set_color("markup_color", c))
        self.options.lineColorChanged.connect(lambda c: self._set_color("line_color", c))
        self.options.penColorChanged.connect(lambda c: self._set_color("pen_color", c))
        self.options.penWidthChanged.connect(self._set_pen_width)
        lay.addWidget(self.options)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.welcome = WelcomePage()
        self.welcome.openRequested.connect(self.open_dialog)
        self.welcome.mergeRequested.connect(self.merge)
        self.welcome.recentRequested.connect(lambda p: self.open_files([p]))
        self.stack.addWidget(self.welcome)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("DocTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)   # ชื่อไฟล์ยาวให้ตัดท้ายด้วย … ไม่ใช่ถูกตัดสองข้าง
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.stack.addWidget(self.tabs)

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.msg = QLabel(tr('พร้อมใช้งาน'))
        self.msg.setStyleSheet(f"color:{MUTED}; padding-left:10px;")
        sb.addWidget(self.msg, 1)
        self.copyright = QLabel(COPYRIGHT)
        self.copyright.setStyleSheet(f"color:{MUTED}; font-size:8.5pt; padding-right:18px;")
        sb.addPermanentWidget(self.copyright)

        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 2, 12, 2)
        h.setSpacing(6)
        lbl = QLabel(tr('หน้า'))
        lbl.setStyleSheet(f"color:{MUTED};")
        self.page_spin = QLineEdit("1")
        self.page_spin.setValidator(QIntValidator(1, 99999))
        self.page_spin.setFixedWidth(56)
        self.page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_spin.editingFinished.connect(self._page_entered)
        self.page_total = QLabel("/ 0")
        self.page_total.setStyleSheet(f"color:{MUTED};")
        for w in (lbl, self.page_spin, self.page_total):
            h.addWidget(w)
        h.addSpacing(18)
        zo = self._small_btn("minus", tr('ซูมออก'), self.act_zoom_out)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 400)
        self.zoom_slider.setFixedWidth(150)
        self.zoom_slider.valueChanged.connect(lambda v: self._tab_call("view.set_zoom")(v / 75.0))
        zi = self._small_btn("plus", tr('ซูมเข้า'), self.act_zoom_in)
        self.zoom_lbl = QLabel("100%")
        self.zoom_lbl.setFixedWidth(46)
        self.zoom_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fw = self._small_btn("arrow-expand-horizontal", tr('พอดีกว้าง'), self.act_fit_width)
        fp = self._small_btn("fit-to-page-outline", tr('พอดีหน้า'), self.act_fit_page)
        for w in (zo, self.zoom_slider, zi, self.zoom_lbl, fw, fp):
            h.addWidget(w)
        sb.addPermanentWidget(box)

    def _page_entered(self) -> None:
        t = self.current_tab()
        if t and self.page_spin.text().isdigit():
            n = max(1, min(int(self.page_spin.text()), t.model.page_count))
            t.go_to_page(n - 1)
            self.page_spin.setText(str(n))
            t.view.setFocus()

    def _small_btn(self, ic: str, tip: str, action: QAction) -> QToolButton:
        b = QToolButton()
        b.setIcon(icon(ic))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.clicked.connect(action.trigger)
        return b

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.on_escape)
        QShortcut(QKeySequence("Ctrl+Tab"), self, activated=lambda: self._cycle_tab(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self, activated=lambda: self._cycle_tab(-1))

    # ───────────────────────── แท็บ ─────────────────────────
    def current_tab(self) -> DocTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocTab) and self.stack.currentWidget() is self.tabs else None

    def all_tabs(self) -> list[DocTab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]  # type: ignore[misc]

    def _cycle_tab(self, d: int) -> None:
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    def add_tab(self, model: PdfModel) -> DocTab:
        tab = DocTab(model, self)
        i = self.tabs.addTab(tab, "")
        tab.titleChanged.connect(lambda t=tab: self._refresh_tab_title(t))
        tab.stateChanged.connect(self.update_state)
        tab.message.connect(self.show_message)
        self._refresh_tab_title(tab)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentIndex(i)
        return tab

    def _refresh_tab_title(self, tab: DocTab) -> None:
        i = self.tabs.indexOf(tab)
        if i < 0:
            return
        self.tabs.setTabText(i, tab.title())
        self.tabs.setTabToolTip(i, tab.title())
        self.tabs.setTabToolTip(i, tab.model.path or tr('ยังไม่ได้บันทึก'))
        if tab is self.current_tab():
            self._update_window_title()

    def _update_window_title(self) -> None:
        t = self.current_tab()
        self.setWindowTitle(f"{t.title()} — {APP_NAME}" if t else APP_NAME)

    def _on_tab_changed(self, _=None) -> None:
        t = self.current_tab()
        if t:
            t.apply_tool_state()
        self.update_state()

    def close_tab(self, index: int) -> None:
        tab = self.tabs.widget(index)
        if not isinstance(tab, DocTab) or not tab.maybe_save():
            return
        self.tabs.removeTab(index)
        tab.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentWidget(self.welcome)
            self.welcome.set_recent(self.recent_files())
        self.update_state()

    def close_current(self) -> None:
        if self.tabs.count():
            self.close_tab(self.tabs.currentIndex())

    # ───────────────────────── เปิดไฟล์ ─────────────────────────
    def open_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr('เปิดไฟล์'), self.start_dir(), PDF_FILTER)
        if files:
            self.open_files(files)

    def open_files(self, paths: list[str]) -> None:
        for p in paths:
            p = str(Path(p))
            if not os.path.exists(p):
                QMessageBox.warning(self, tr('ไม่พบไฟล์'), p)
                continue
            for i, t in enumerate(self.all_tabs()):
                if t.model.path and os.path.normcase(os.path.abspath(t.model.path)) == os.path.normcase(os.path.abspath(p)):
                    self.stack.setCurrentWidget(self.tabs)
                    self.tabs.setCurrentIndex(i)
                    break
            else:
                model = self._load_model(p)
                if model is not None:
                    self.add_tab(model)
                    if model.path:
                        self.remember_recent(model.path)

    def _load_model(self, path: str) -> PdfModel | None:
        pw = None
        for _ in range(3):
            try:
                return PdfModel.open_path(path, pw)
            except PermissionError:
                pw = ask_password(self, Path(path).name)
                if pw is None:
                    return None
            except Exception as e:
                QMessageBox.warning(self, tr('เปิดไฟล์ไม่ได้'), tr('{0}\n\nไฟล์อาจเสียหายหรือไม่ใช่ไฟล์ PDF\n({1})').format((Path(path).name), (e)))
                return None
        QMessageBox.warning(self, tr('รหัสผ่านไม่ถูกต้อง'), tr('ใส่รหัสผ่านผิดหลายครั้ง'))
        return None

    def merge(self) -> None:
        initial: list[str] = []
        t = self.current_tab()
        if t and t.model.path and not t.model.dirty:
            initial.append(t.model.path)
        dlg = MergeDialog(self, initial, self.start_dir())
        if dlg.exec() == MergeDialog.DialogCode.Accepted and dlg.result_path:
            self.remember_dir(dlg.result_path)
            self.show_message(tr('รวมไฟล์สำเร็จ ({0} หน้า): {1}').format((dlg.result_pages), (dlg.result_path)))
            if dlg.chk_open.isChecked():
                self.open_files([dlg.result_path])

    def protect(self) -> None:
        t = self.current_tab()
        dlg = PasswordDialog(self, t is not None, t.model.title if t else "", self.start_dir())
        if dlg.exec() != PasswordDialog.DialogCode.Accepted:
            return
        kw = dlg.values()
        try:
            if not dlg.many and t is not None:
                base = Path(t.model.path).stem if t.model.path else tr('เอกสาร')
                folder = str(Path(t.model.path).parent) if t.model.path else self.start_dir()
                out, _ = QFileDialog.getSaveFileName(self, tr('บันทึกไฟล์ที่ตั้งรหัสผ่าน'),
                                                     str(Path(folder) / f"{base}_protected.pdf"), "PDF (*.pdf)")
                if not out:
                    return
                if not out.lower().endswith(".pdf"):
                    out += ".pdf"
                with t.model.baked() as d:
                    ops.save_protected(d, out, **kw)
                self.remember_dir(out)
                self.show_message(tr('บันทึกไฟล์ที่มีรหัสผ่านแล้ว: {0}').format((out)))
                QMessageBox.information(self, tr('ตั้งรหัสผ่านสำเร็จ'),
                                        tr('บันทึกแล้ว:\n{0}\n\nไฟล์เปิดอยู่ในโปรแกรมยังเป็นฉบับไม่มีรหัสผ่าน — แจกไฟล์ที่ลงท้าย _protected ให้พนักงาน').format((out)))
                return
            folder = QFileDialog.getExistingDirectory(self, tr('เลือกโฟลเดอร์สำหรับไฟล์ที่ตั้งรหัสผ่านแล้ว'), self.start_dir())
            if not folder:
                return
            ok, bad = 0, []
            for f in dlg.files:
                try:
                    ops.protect_file(f, Path(folder) / f"{Path(f).stem}_protected.pdf", **kw)
                    ok += 1
                except PermissionError:
                    bad.append(tr("{0} — มีรหัสผ่านอยู่แล้ว (เปิดในโปรแกรมด้วยรหัสเดิมแล้ว 'ตั้งรหัสผ่าน' ใหม่)").format((Path(f).name)))
                except Exception as e:
                    bad.append(f"{Path(f).name} — {e}")
            msg = tr('ตั้งรหัสผ่านสำเร็จ {0} ไฟล์ ที่ {1}').format((ok), (folder))
            self.show_message(msg)
            QMessageBox.information(self, tr('ตั้งรหัสผ่านเสร็จแล้ว'), msg + ((tr('\n\nไม่สำเร็จ:\n') + "\n".join(bad)) if bad else ""))
        except Exception as e:
            QMessageBox.critical(self, tr('ตั้งรหัสผ่านไม่สำเร็จ'), str(e))

    # ───────────────────────── คำสั่งทั่วไป ─────────────────────────
    def undo(self) -> None:
        t = self.current_tab()
        if t:
            t.model.undo()

    def redo(self) -> None:
        t = self.current_tab()
        if t:
            t.model.redo()

    def copy(self) -> None:
        t = self.current_tab()
        if not t:
            return
        if t.view.selected_objects():
            t.copy_object()
        elif t.view.copy_selection():
            self.show_message(tr('คัดลอกข้อความแล้ว'))

    def select_all(self) -> None:
        t = self.current_tab()
        if not t:
            return
        if self.tool in (Tool.SELECT, Tool.TEXT, Tool.IMAGE, Tool.EDIT_TEXT) and any(
                o.page == t.view.current_page for o in t.model.objects) and not t.view.has_selection():
            t.view.select_all_objects(t.view.current_page)      # มีวัตถุลอยในหน้านี้ → เลือกทั้งหมด
            return
        t.view.select_all_current()

    def toggle_thumbs(self) -> None:
        on = self.act_thumbs.isChecked()
        for t in self.all_tabs():
            t.thumb_panel.setVisible(on)

    def on_escape(self) -> None:
        t = self.current_tab()
        if not t:
            return
        if t.search_wrap.isVisible():
            t.close_search()
        elif t.view.selected_objects():
            t.view.select_object(None)
        elif self.tool != Tool.SELECT or t.view.has_selection():
            t.view.clear_selection()
            self.set_tool(Tool.SELECT)

    # ── เครื่องคิดเลข / คิดงวดเงิน (หน้าต่างลอย เปิดค้างไว้ได้) ──
    def present_settings(self) -> None:
        from .presenter import PresentOptions, PresentOptionsDialog
        dlg = PresentOptionsDialog(self, PresentOptions.load())
        if dlg.exec() == PresentOptionsDialog.DialogCode.Accepted:
            dlg.values().save()
            self.show_message(tr('บันทึกการตั้งค่านำเสนอแล้ว'))

    def _front(self, dlg) -> None:
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def show_calculator(self) -> None:
        if getattr(self, "_calc_dlg", None) is None:
            from .calcdialogs import CalculatorDialog
            self._calc_dlg = CalculatorDialog(self)
            self._calc_dlg.insertText.connect(lambda s: self._with_tab(lambda t: t.insert_text_value(s)))
        self._front(self._calc_dlg)

    def show_installments(self) -> None:
        if getattr(self, "_inst_dlg", None) is None:
            from .calcdialogs import InstallmentDialog
            self._inst_dlg = InstallmentDialog(
                self,
                page_text=lambda: (self.current_tab().page_text() if self.current_tab() else ""),
                selected_text=lambda: (self.current_tab().view.selected_text() if self.current_tab() else ""),
            )
            self._inst_dlg.insertImage.connect(lambda b: self._with_tab(lambda t: t.insert_png(b)))
        self._front(self._inst_dlg)

    def _with_tab(self, fn) -> None:
        t = self.current_tab()
        if t is None:
            self.show_message(tr('เปิดเอกสารก่อนจึงจะวางลงหน้าได้'))
            return
        fn(t)
        self.activateWindow()

    def show_message(self, text: str) -> None:
        self.msg.setText(text)

    # ───────────────────────── เครื่องมือ ─────────────────────────
    def set_tool(self, tool: Tool) -> None:
        self.tool = tool
        self.tool_actions[tool].setChecked(True)
        self.options.set_tool(tool.value)
        for t in self.all_tabs():
            t.view.set_tool(tool)
        self.update_state()

    def _set_color(self, attr: str, c: QColor) -> None:
        setattr(self, attr, QColor(c))
        self.settings.setValue(attr, c.name())
        for t in self.all_tabs():
            t.apply_tool_state()

    def _set_pen_width(self, w: float) -> None:
        self.pen_width = w
        self.settings.setValue("pen_width", w)
        for t in self.all_tabs():
            t.apply_tool_state()

    # ───────────────────────── อัปเดตสถานะปุ่ม ─────────────────────────
    def update_state(self) -> None:
        t = self.current_tab()
        has = t is not None
        for a in self.doc_actions:
            a.setEnabled(has)
        self.options.setVisible(has)
        self._update_window_title()
        if not has:
            self.page_spin.setEnabled(False)
            self.zoom_slider.setEnabled(False)
            self.zoom_lbl.setText("")
            self.page_total.setText("/ 0")
            return
        m, v = t.model, t.view
        self.act_undo.setEnabled(m.can_undo())
        self.act_redo.setEnabled(m.can_redo())
        sel = v.has_selection()
        obj = v.selected_object()
        objs = v.selected_objects()
        for a in (self.act_highlight_sel, self.act_underline_sel, self.act_strike_sel):
            a.setEnabled(sel)
        self.act_copy.setEnabled(sel or bool(objs))
        for a in (self.act_obj_dup, self.act_obj_delete, self.act_obj_front, self.act_obj_back):
            a.setEnabled(bool(objs))
        self.act_obj_edit.setEnabled(obj is not None and obj.is_text)
        for a in (self.act_img_crop, self.act_img_removebg, self.act_img_tilt_l, self.act_img_tilt_r, self.act_img_straight):
            a.setEnabled(obj is not None and not obj.is_text)
        self.act_save.setEnabled(True)
        sp = self.page_spin
        sp.setEnabled(True)
        if not sp.hasFocus():
            sp.setText(str(v.current_page + 1))
        self.page_total.setText(f"/ {m.page_count}")
        pct = max(10, min(400, round(v.zoom * 75)))
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setEnabled(True)
        self.zoom_slider.setValue(pct)
        self.zoom_slider.blockSignals(False)
        self.zoom_lbl.setText(f"{pct}%")
        self.act_thumbs.setChecked(t.thumb_panel.isVisible())

    # ───────────────────────── ลากไฟล์มาวาง ─────────────────────────
    def _urls_ok(self, ev) -> bool:
        return ev.mimeData().hasUrls() and any(
            Path(u.toLocalFile()).suffix.lower() in ACCEPT_EXT for u in ev.mimeData().urls() if u.isLocalFile()
        )

    def dragEnterEvent(self, ev):  # noqa: N802
        if self._urls_ok(ev):
            ev.acceptProposedAction()
            if self.stack.currentWidget() is self.welcome:
                self.welcome.set_drag(True)

    def dragLeaveEvent(self, ev):  # noqa: N802
        self.welcome.set_drag(False)

    def dropEvent(self, ev):  # noqa: N802
        self.welcome.set_drag(False)
        files = [u.toLocalFile() for u in ev.mimeData().urls()
                 if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in ACCEPT_EXT]
        if files:
            ev.acceptProposedAction()
            self.open_files(files)

    # ───────────────────────── ปิดโปรแกรม ─────────────────────────
    def _change_language(self, code: str) -> None:
        if code == LANG:
            return
        r = QMessageBox.question(
            self, tr('ภาษา / Language'),
            tr('ต้องปิดและเปิดโปรแกรมใหม่เพื่อเปลี่ยนภาษา ดำเนินการต่อหรือไม่?'))
        if r != QMessageBox.Yes:
            return
        set_lang(code)
        self._restart_after_close = True
        self.close()
        if self.isVisible():          # ผู้ใช้กดยกเลิกตอนถามบันทึกไฟล์
            self._restart_after_close = False

    def closeEvent(self, ev):  # noqa: N802
        for t in self.all_tabs():
            self.tabs.setCurrentWidget(t)
            if not t.maybe_save():
                ev.ignore()
                return
        self.settings.setValue("geometry", self.saveGeometry())
        ev.accept()
        if getattr(self, "_restart_after_close", False):
            restart_app()

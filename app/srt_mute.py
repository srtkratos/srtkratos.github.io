# -*- coding: utf-8 -*-
"""
SRT MUTE — كتم طارئ لكل الميكروفونات بضغطة زر
واجهة عصرية + تشغيل خفي في الخلفية + تكامل مع ويندوز.
"""

import json
import os
import queue
import socket
import sys
import threading
import traceback
from ctypes import POINTER, cast

APP_NAME = "SRT MUTE"
VERSION = "1.0.1"
UPDATE_REPO = "srtkratos/srtkratos.github.io"
UPDATE_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
SINGLETON_PORT = 50531

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

# ===========================================================================
#   تجهيز ذاتي: يثبّت المكتبات الناقصة بنفس نسخة بايثون التي تشغّل التطبيق
# ===========================================================================
REQUIRED = [
    ("comtypes", "comtypes>=1.4.1"),
    ("pycaw", "pycaw>=20240210"),
    ("keyboard", "keyboard>=0.13.5"),
    ("customtkinter", "customtkinter>=5.2.2"),
    ("pystray", "pystray>=0.19.5"),
    ("PIL", "Pillow>=10.0.0"),
    ("arabic_reshaper", "arabic-reshaper>=3.0.0"),
    ("bidi", "python-bidi>=0.4.2"),
]


def _missing_packages():
    import importlib.util
    importlib.invalidate_caches()
    return [(mod, spec) for mod, spec in REQUIRED
            if importlib.util.find_spec(mod) is None]


def _splash(text):
    """نافذة صغيرة أثناء التثبيت الأول (tkinter جزء من بايثون نفسه)."""
    try:
        import tkinter as _tk
        win = _tk.Tk()
        win.title("SRT MUTE")
        win.configure(bg="#0b0d13")
        win.geometry("420x120")
        win.resizable(False, False)
        _tk.Label(win, text="SRT MUTE", bg="#0b0d13", fg="#e9edf5",
                  font=("Segoe UI", 16, "bold")).pack(pady=(22, 4))
        _tk.Label(win, text=text, bg="#0b0d13", fg="#8992a8",
                  font=("Segoe UI", 10)).pack()
        win.update()
        return win
    except Exception:
        return None


def ensure_packages():
    import subprocess
    missing = _missing_packages()
    if not missing:
        return True, ""

    print("[SRT MUTE] installing missing packages:",
          ", ".join(m for m, _ in missing))
    win = _splash("First-time setup — installing components…")

    base = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "--no-input", "--quiet"]
    specs = [spec for _m, spec in missing]
    log = ""
    try:
        res = subprocess.run(base + specs, capture_output=True, text=True)
        log = (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0 and "No module named pip" in log:
            subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"],
                           capture_output=True, text=True)
            res = subprocess.run(base + specs, capture_output=True, text=True)
            log = (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0:
            res = subprocess.run(base + ["--user"] + specs,
                                 capture_output=True, text=True)
            log += (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0:
            res = subprocess.run(base + ["--break-system-packages"] + specs,
                                 capture_output=True, text=True)
            log += (res.stdout or "") + (res.stderr or "")
    except Exception as exc:
        log += f"\n{exc}"
    finally:
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    still = _missing_packages()
    if still:
        return False, ("لم أتمكن من تثبيت: "
                       + ", ".join(m for m, _ in still)
                       + "\n\n" + log.strip()[-1200:])
    return True, ""


def _fatal(message):
    print("\n[SRT MUTE] " + message)
    try:
        import tkinter as _tk
        from tkinter import messagebox as _mb
        root = _tk.Tk()
        root.withdraw()
        _mb.showerror("SRT MUTE", message)
        root.destroy()
    except Exception:
        pass


_ok, _why = ensure_packages()
if not _ok:
    _fatal("تعذّر تجهيز المكتبات المطلوبة.\n\n" + _why
           + "\n\nجرّب تشغيل install.bat كمسؤول، أو تأكد من الاتصال بالإنترنت.")
    sys.exit(1)

ICON_PATH = os.path.join(BASE_DIR, "icon.ico")

DEFAULTS = {
    "hotkey": "f8",
    "hotkey2": "ctrl+alt+m",
    "mode": "toggle",          # toggle | hold
    "beep": True,
    "overlay": False,          # مطفأ افتراضياً — يفعّله من يريد تأكيداً بصرياً
    "overlay_text": "MIC OFF",
    "overlay_pos": "top",      # top | bottom
    "start_muted": False,
    "run_at_startup": False,
    "close_to_tray": True,
    "hide_tray": False,        # الوضع الخفي: بدون أيقونة في الشريط
    "devices": [],
}


CONFIG_SCHEMA = 2


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    # ترقية: الشريط على الشاشة صار مطفأ افتراضياً
    if int(cfg.get("schema", 1)) < CONFIG_SCHEMA:
        cfg["overlay"] = False
        cfg["schema"] = CONFIG_SCHEMA
        save_config(cfg)
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        traceback.print_exc()
        return False


# ------------------------------------------------ تصحيح شكل العربية في الواجهة
try:
    import arabic_reshaper
    try:
        from bidi.algorithm import get_display
    except Exception:
        from bidi import get_display

    def ar(text):
        try:
            return get_display(arabic_reshaper.reshape(str(text)))
        except Exception:
            return str(text)
except Exception:
    def ar(text):
        return str(text)


# ------------------------------------------------------------------ طبقة الصوت
import comtypes
from comtypes import CLSCTX_ALL

try:
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
except Exception:
    from pycaw.utils import AudioUtilities
    from pycaw.api.endpointvolume import IAudioEndpointVolume

try:
    from pycaw.constants import EDataFlow, DEVICE_STATE
    E_CAPTURE = EDataFlow.eCapture.value
    STATE_ACTIVE = DEVICE_STATE.ACTIVE.value
except Exception:
    E_CAPTURE = 1
    STATE_ACTIVE = 1

import keyboard

try:
    import winsound
except Exception:
    winsound = None


def _device_label(dev):
    try:
        name = AudioUtilities.CreateDevice(dev).FriendlyName
        if name:
            return str(name)
    except Exception:
        pass
    return "Microphone"


def capture_devices():
    found = []
    try:
        enumerator = AudioUtilities.GetDeviceEnumerator()
        collection = enumerator.EnumAudioEndpoints(E_CAPTURE, STATE_ACTIVE)
        for i in range(collection.GetCount()):
            try:
                dev = collection.Item(i)
                dev_id = str(dev.GetId())
                iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                found.append((dev_id, _device_label(dev),
                              cast(iface, POINTER(IAudioEndpointVolume))))
            except Exception:
                continue
    except Exception:
        traceback.print_exc()
    return found


class MicEngine(threading.Thread):
    """خيط مخصص لـ COM: كل عمليات الكتم تمر من هنا."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.commands = queue.Queue()
        self.muted = False
        self.device_count = 0
        self.on_change = None
        self._last_applied = None

    def toggle(self, *_):
        self.commands.put(("toggle", None))

    def mute(self, *_):
        self.commands.put(("set", True))

    def unmute(self, *_):
        self.commands.put(("set", False))

    def refresh(self, *_):
        self.commands.put(("refresh", None))

    def list_devices(self, callback):
        self.commands.put(("list", callback))

    def stop(self, *_):
        self.commands.put(("quit", None))

    def run(self):
        comtypes.CoInitialize()
        try:
            if self.cfg.get("start_muted"):
                self._apply(True, force=True)
            else:
                self._refresh_state()
            while True:
                action, value = self.commands.get()
                try:
                    if action == "quit":
                        break
                    elif action == "toggle":
                        self._apply(not self._is_muted())
                    elif action == "set":
                        self._apply(bool(value))
                    elif action == "refresh":
                        self._refresh_state()
                    elif action == "list":
                        value([(i, n, bool(v.GetMute())) for i, n, v in capture_devices()])
                except Exception:
                    traceback.print_exc()
        finally:
            comtypes.CoUninitialize()

    def _targets(self):
        chosen = self.cfg.get("devices") or []
        devices = capture_devices()
        if not chosen:
            return devices
        return [d for d in devices if d[0] in chosen] or devices

    def _is_muted(self):
        for _i, _n, vol in self._targets():
            try:
                if not vol.GetMute():
                    return False
            except Exception:
                continue
        return True

    def _refresh_state(self):
        targets = self._targets()
        self.device_count = len(targets)
        self.muted = self._is_muted()
        self._last_applied = self.muted
        self._notify()

    def _apply(self, muted, force=False):
        # في وضع «أثناء الضغط» يكرر ويندوز الضغطة، فنتجاهل التكرار
        if not force and self._last_applied == muted:
            return
        self._last_applied = muted
        names = []
        for _i, name, vol in self._targets():
            try:
                vol.SetMute(1 if muted else 0, None)
                names.append(name)
            except Exception:
                continue
        self.muted = muted
        self.device_count = len(names)
        print(f"[{APP_NAME}] {'MUTED' if muted else 'LIVE'} -> {', '.join(names) or '-'}")
        if self.cfg.get("beep") and winsound:
            try:
                if muted:
                    winsound.Beep(420, 90); winsound.Beep(300, 110)
                else:
                    winsound.Beep(700, 80); winsound.Beep(1000, 100)
            except Exception:
                pass
        self._notify()

    def _notify(self):
        if self.on_change:
            try:
                self.on_change(self.muted, self.device_count)
            except Exception:
                traceback.print_exc()


# --------------------------------------------------------- التشغيل مع ويندوز
def startup_file():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                        "Start Menu", "Programs", "Startup", "SRTMute.bat")


def launch_command():
    if getattr(sys, "frozen", False):
        return f'start "" "{os.path.abspath(sys.executable)}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    runner = pyw if os.path.exists(pyw) else exe
    return f'start "" "{runner}" "{os.path.abspath(__file__)}"'


def set_run_at_startup(enabled):
    path = startup_file()
    try:
        if enabled:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("@echo off\r\n")
                f.write(f'cd /d "{BASE_DIR}"\r\n')
                f.write(launch_command() + "\r\n")
        elif os.path.exists(path):
            os.remove(path)
        return True
    except Exception:
        traceback.print_exc()
        return False


# ------------------------------------------------------------- نسخة واحدة فقط
def claim_singleton():
    """يرجع المقبس إن كنا النسخة الأولى، أو None بعد إيقاظ النسخة العاملة."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    try:
        srv.bind(("127.0.0.1", SINGLETON_PORT))
        srv.listen(5)
        return srv
    except OSError:
        try:
            c = socket.create_connection(("127.0.0.1", SINGLETON_PORT), timeout=1.5)
            c.sendall(b"show")
            c.close()
        except Exception:
            pass
        return None


# ----------------------------------------------------------- أيقونة شريط المهام
class Tray(threading.Thread):
    def __init__(self, engine, app):
        super().__init__(daemon=True)
        self.engine = engine
        self.app = app
        self.icon = None

    def _image(self, muted):
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=(239, 68, 68, 255) if muted else (34, 197, 94, 255))
        d.rounded_rectangle((27, 15, 37, 35), radius=5, fill="white")
        d.arc((22, 27, 42, 45), start=0, end=180, fill="white", width=4)
        d.rectangle((31, 43, 33, 49), fill="white")
        if muted:
            d.line((13, 51, 51, 13), fill="white", width=6)
        return img

    def run(self):
        try:
            import pystray
            from pystray import Menu, MenuItem as Item
        except Exception:
            print(f"[{APP_NAME}] pystray غير متاح.")
            return
        try:
            self.icon = pystray.Icon(
                "srt_mute", icon=self._image(self.engine.muted), title=APP_NAME,
                menu=Menu(
                    Item(ar("كتم / فتح"), self.engine.toggle, default=True),
                    Item(ar("فتح نافذة التحكم"), lambda *a: self.app.request_show()),
                    Menu.SEPARATOR,
                    Item(ar("كتم الكل"), self.engine.mute),
                    Item(ar("فتح الكل"), self.engine.unmute),
                    Menu.SEPARATOR,
                    Item(ar("إنهاء"), lambda *a: self.app.request_quit()),
                ),
            )
            self.icon.run()
        except Exception:
            traceback.print_exc()

    def update(self, muted, count):
        if not self.icon:
            return
        try:
            self.icon.icon = self._image(muted)
            self.icon.title = f"{APP_NAME} — {'MUTED' if muted else 'LIVE'} ({count})"
        except Exception:
            pass

    def shutdown(self):
        try:
            if self.icon:
                self.icon.stop()
        except Exception:
            pass


# ------------------------------------------------------------ التحديث التلقائي
def _version_parts(text):
    import re
    nums = [int(n) for n in re.findall(r"\d+", str(text))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def check_for_update():
    """يسأل GitHub عن آخر إصدار. يرجع (الإصدار, رابط المثبّت) أو None."""
    import json
    import urllib.request
    try:
        req = urllib.request.Request(
            UPDATE_API,
            headers={"User-Agent": f"SRT-MUTE/{VERSION}",
                     "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except Exception as exc:
        print(f"[{APP_NAME}] update check failed: {exc}")
        return None

    tag = str(data.get("tag_name") or "").lstrip("vV")
    url = None
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".exe"):
            url = asset.get("browser_download_url")
            break
    if tag and url and _version_parts(tag) > _version_parts(VERSION):
        return tag, url
    return None


def download_and_launch_update(url, on_progress=None):
    """ينزّل المثبّت ثم يشغّله. يرجع (نجح, رسالة)."""
    import tempfile
    import urllib.request
    import subprocess
    target = os.path.join(tempfile.gettempdir(), "SRT-MUTE-Setup.exe")
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": f"SRT-MUTE/{VERSION}"})
        with urllib.request.urlopen(req, timeout=60) as resp, \
                open(target, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if on_progress and total:
                    on_progress(int(done * 100 / total))
        subprocess.Popen([target], close_fds=True)
        return True, ""
    except Exception as exc:
        return False, str(exc)


# ===========================================================================
#                                الواجهة
# ===========================================================================
import tkinter as tk
import customtkinter as ctk

ctk.set_appearance_mode("dark")

BG     = "#0b0d13"
CARD   = "#141a26"
CARD2  = "#1b2333"
BORDER = "#242d40"
TXT    = "#e9edf5"
MUT    = "#8992a8"
ACC    = "#4f7cff"
ACCH   = "#3a66e8"
GRN    = "#22c55e"
GRNH   = "#16a34a"
RED    = "#ef4444"
REDH   = "#dc2626"


class App:
    def __init__(self, singleton_sock=None):
        self.cfg = load_config()
        self.engine = MicEngine(self.cfg)
        self.engine.on_change = self._engine_changed

        self._pending_show = False
        self._pending_quit = False
        self._capturing = False
        self._capture_done = False
        self._capture_result = None
        self._device_rows = []
        self._devices_dirty = False
        self._state = (False, 0)
        self._state_dirty = False
        self._dev_vars = {}
        self._dev_dots = {}
        self.overlay_win = None
        self._overlay_shown = False
        self._update_result = None
        self._update_dirty = False
        self._update_url = None
        self._update_dl = None
        self._update_dl_done = False
        self._dl_pct = 0

        self.root = ctk.CTk()
        self.root.title(APP_NAME)
        self.root.configure(fg_color=BG)
        self.root.geometry("560x790")
        self.root.minsize(520, 620)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        try:
            if os.path.exists(ICON_PATH):
                self.root.iconbitmap(ICON_PATH)
        except Exception:
            pass

        self.f_title = ctk.CTkFont(family="Segoe UI", size=22, weight="bold")
        self.f_hero  = ctk.CTkFont(family="Segoe UI", size=24, weight="bold")
        self.f_btn   = ctk.CTkFont(family="Segoe UI", size=15, weight="bold")
        self.f_body  = ctk.CTkFont(family="Segoe UI", size=13)
        self.f_small = ctk.CTkFont(family="Segoe UI", size=11)
        self.f_mono  = ctk.CTkFont(family="Consolas", size=14, weight="bold")

        self._build()

        self.tray = None
        if not self.cfg.get("hide_tray"):
            self.tray = Tray(self.engine, self)
            self.tray.start()

        self.engine.start()
        self._register_hotkeys()

        if singleton_sock is not None:
            threading.Thread(target=self._listen_singleton,
                             args=(singleton_sock,), daemon=True).start()

        self.root.after(150, self._poll)
        self.refresh_devices()
        self.root.after(2500, lambda: self._check_update(False))

    # ------------------------------------------------------------ أدوات بناء
    def _card(self, parent, **kw):
        return ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16,
                            border_width=1, border_color=BORDER, **kw)

    def _title(self, parent, text):
        ctk.CTkLabel(parent, text=ar(text), font=self.f_body, text_color=MUT,
                     anchor="e").pack(fill="x", padx=16, pady=(14, 6))

    def _switch(self, parent, text, key, command=None):
        var = tk.BooleanVar(value=bool(self.cfg.get(key)))
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=5)
        sw = ctk.CTkSwitch(
            row, text=ar(text), variable=var, font=self.f_body, text_color=TXT,
            progress_color=ACC, button_color="#dfe4ef", button_hover_color="#ffffff",
            fg_color="#2a3348", width=44, switch_width=42, switch_height=22,
            command=lambda: (self._set(key, bool(var.get())),
                             command() if command else None),
        )
        sw.pack(side="right")
        return var

    def _set(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)
        self._toast()

    # ------------------------------------------------------------ بناء الواجهة
    def _build(self):
        root = self.root

        # ---------- العنوان ----------
        head = ctk.CTkFrame(root, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(16, 6))
        ctk.CTkLabel(head, text="SRT  MUTE", font=self.f_title,
                     text_color=TXT).pack(side="right")
        ctk.CTkLabel(head, text=ar("كتم فوري لكل الميكروفونات"), font=self.f_small,
                     text_color=MUT).pack(side="right", padx=10)

        # ---------- شريط التحديث (مخفي حتى يوجد تحديث) ----------
        self.upd_bar = ctk.CTkFrame(root, fg_color="#15291c", corner_radius=12,
                                    border_width=1, border_color=GRN)
        self.upd_btn = ctk.CTkButton(
            self.upd_bar, text=ar("حدّث الآن"), width=118, height=34,
            corner_radius=9, fg_color=GRN, hover_color=GRNH,
            text_color="#06120a", font=self.f_body, command=self._do_update)
        self.upd_btn.pack(side="left", padx=12, pady=9)
        self.upd_lbl = ctk.CTkLabel(self.upd_bar, text="", font=self.f_body,
                                    text_color=TXT)
        self.upd_lbl.pack(side="right", padx=14, pady=9)

        # ---------- بطاقة الحالة ----------
        hero = self._card(root)
        self.hero = hero
        hero.pack(fill="x", padx=18, pady=8)

        line = ctk.CTkFrame(hero, fg_color="transparent")
        line.pack(fill="x", padx=18, pady=(18, 0))
        self.hero_lbl = ctk.CTkLabel(line, text="...", font=self.f_hero, text_color=TXT)
        self.hero_lbl.pack(side="right")
        self.hero_dot = ctk.CTkLabel(line, text="●", font=self.f_hero, text_color=GRN)
        self.hero_dot.pack(side="right", padx=(0, 10))

        self.hero_sub = ctk.CTkLabel(hero, text="", font=self.f_small, text_color=MUT)
        self.hero_sub.pack(fill="x", padx=18, pady=(2, 12))

        self.hero_btn = ctk.CTkButton(
            hero, text="...", font=self.f_btn, height=56, corner_radius=14,
            fg_color=RED, hover_color=REDH, text_color="white",
            command=lambda: self.engine.toggle(),
        )
        self.hero_btn.pack(fill="x", padx=18, pady=(0, 18))

        # ---------- شرائح المعلومات ----------
        chips = ctk.CTkFrame(root, fg_color="transparent")
        chips.pack(fill="x", padx=18, pady=(2, 6))
        self.chip_key = self._chip(chips, "الزر")
        self.chip_mode = self._chip(chips, "الوضع")
        self.chip_dev = self._chip(chips, "الميكروفونات")

        # ---------- التبويبات ----------
        self.tabs = ctk.CTkTabview(
            root, fg_color=CARD, segmented_button_fg_color=CARD2,
            segmented_button_selected_color=ACC,
            segmented_button_selected_hover_color=ACCH,
            segmented_button_unselected_color=CARD2,
            segmented_button_unselected_hover_color="#242d40",
            text_color=TXT, corner_radius=16, border_width=1, border_color=BORDER,
            anchor="n",
        )
        self.tabs.pack(fill="both", expand=True, padx=18, pady=6)
        t_keys = self.tabs.add(ar("الأزرار"))
        t_mics = self.tabs.add(ar("الميكروفونات"))
        t_alert = self.tabs.add(ar("التنبيهات"))
        t_gen = self.tabs.add(ar("عام"))

        self._build_keys(t_keys)
        self._build_mics(t_mics)
        self._build_alerts(t_alert)
        self._build_general(t_gen)

        # ---------- الأسفل ----------
        foot = ctk.CTkFrame(root, fg_color="transparent")
        foot.pack(fill="x", padx=18, pady=(4, 14))
        ctk.CTkButton(
            foot, text=ar("إخفاء التطبيق في الخلفية"), font=self.f_btn, height=46,
            corner_radius=12, fg_color=ACC, hover_color=ACCH,
            command=self._hide_to_background,
        ).pack(fill="x")
        self.toast_lbl = ctk.CTkLabel(foot, text=ar("التغييرات تُحفظ تلقائياً"),
                                      font=self.f_small, text_color=MUT)
        self.toast_lbl.pack(pady=(6, 0))

    def _chip(self, parent, title):
        box = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12,
                           border_width=1, border_color=BORDER)
        box.pack(side="right", expand=True, fill="x", padx=4)
        ctk.CTkLabel(box, text=ar(title), font=self.f_small,
                     text_color=MUT).pack(pady=(8, 0))
        val = ctk.CTkLabel(box, text="—", font=self.f_body, text_color=TXT)
        val.pack(pady=(0, 8))
        return val

    # ------------------------------------------------------------ تبويب الأزرار
    def _build_keys(self, tab):
        self._title(tab, "الزر الرئيسي")
        r1 = ctk.CTkFrame(tab, fg_color="transparent")
        r1.pack(fill="x", padx=16)
        self.hk1_btn = ctk.CTkButton(r1, text=ar("تغيير"), width=92, height=36,
                                     corner_radius=10, font=self.f_body,
                                     fg_color=ACC, hover_color=ACCH,
                                     command=lambda: self._capture("hotkey"))
        self.hk1_btn.pack(side="left")
        self.hk1_lbl = ctk.CTkLabel(r1, text="", font=self.f_mono, text_color=TXT,
                                    fg_color=CARD2, corner_radius=10, height=36,
                                    width=180)
        self.hk1_lbl.pack(side="right")

        self._title(tab, "زر احتياطي (اختياري)")
        r2 = ctk.CTkFrame(tab, fg_color="transparent")
        r2.pack(fill="x", padx=16)
        self.hk2_btn = ctk.CTkButton(r2, text=ar("تغيير"), width=92, height=36,
                                     corner_radius=10, font=self.f_body,
                                     fg_color=CARD2, hover_color=BORDER,
                                     command=lambda: self._capture("hotkey2"))
        self.hk2_btn.pack(side="left")
        ctk.CTkButton(r2, text=ar("حذف"), width=70, height=36, corner_radius=10,
                      font=self.f_body, fg_color=CARD2, hover_color=REDH,
                      text_color=MUT, command=self._clear_hk2).pack(side="left", padx=8)
        self.hk2_lbl = ctk.CTkLabel(r2, text="", font=self.f_mono, text_color=TXT,
                                    fg_color=CARD2, corner_radius=10, height=36,
                                    width=180)
        self.hk2_lbl.pack(side="right")

        self.cap_lbl = ctk.CTkLabel(tab, text="", font=self.f_small,
                                    text_color="#f0b23c", anchor="e")
        self.cap_lbl.pack(fill="x", padx=16, pady=(10, 0))

        self._title(tab, "طريقة عمل الزر")
        self.MODE_MAP = {ar("ضغطة تكتم وضغطة تفتح"): "toggle",
                         ar("مكتوم أثناء الضغط فقط"): "hold"}
        self.MODE_REV = {v: k for k, v in self.MODE_MAP.items()}
        self.mode_seg = ctk.CTkSegmentedButton(
            tab, values=list(self.MODE_MAP.keys()), font=self.f_body, height=38,
            corner_radius=10, fg_color=CARD2, selected_color=ACC,
            selected_hover_color=ACCH, unselected_color=CARD2,
            unselected_hover_color=BORDER, text_color=TXT,
            command=self._mode_changed,
        )
        self.mode_seg.pack(fill="x", padx=16)
        self.mode_seg.set(self.MODE_REV.get(self.cfg.get("mode", "toggle")))
        self.mode_hint = ctk.CTkLabel(tab, text="", font=self.f_small,
                                      text_color=MUT, anchor="e")
        self.mode_hint.pack(fill="x", padx=16, pady=(8, 2))
        ctk.CTkLabel(
            tab, text=ar("اضغط «تغيير» ثم اضغط أي زر أو تركيبة أزرار، تُسجَّل فوراً.\n"
                         "الكتم يشمل كل البرامج واللعبة في اللحظة نفسها."),
            font=self.f_small, text_color=MUT, anchor="e", justify="right",
        ).pack(fill="x", padx=16, pady=(10, 14))

    # ------------------------------------------------------- تبويب الميكروفونات
    def _build_mics(self, tab):
        self._title(tab, "اختر ما يتحكم به التطبيق — بدون تحديد يشمل الجميع")
        self.dev_box = ctk.CTkScrollableFrame(tab, fg_color=CARD2, corner_radius=12,
                                              height=210)
        self.dev_box.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        ctk.CTkButton(tab, text=ar("تحديث القائمة"), height=36, corner_radius=10,
                      font=self.f_body, fg_color=CARD2, hover_color=BORDER,
                      command=self.refresh_devices).pack(padx=16, pady=(0, 14),
                                                          anchor="e")

    # ----------------------------------------------------------- تبويب التنبيهات
    def _build_alerts(self, tab):
        self._title(tab, "كيف يخبرك التطبيق بالحالة")
        self._switch(tab, "صوت تنبيه عند الكتم والفتح", "beep")
        self._switch(tab, "أظهر شريطاً على الشاشة للتأكد أن الميك مكتوم", "overlay",
                     command=lambda: self._sync_overlay(self._state[0]))

        self._title(tab, "نص الشريط وموضعه")
        r = ctk.CTkFrame(tab, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(0, 14))
        self.POS_MAP = {ar("أعلى الشاشة"): "top", ar("أسفل الشاشة"): "bottom"}
        self.POS_REV = {v: k for k, v in self.POS_MAP.items()}
        self.pos_menu = ctk.CTkOptionMenu(
            r, values=list(self.POS_MAP.keys()), font=self.f_body, height=36,
            corner_radius=10, fg_color=CARD2, button_color=CARD2,
            button_hover_color=BORDER, text_color=TXT, width=140,
            command=self._pos_changed,
        )
        self.pos_menu.pack(side="left")
        self.pos_menu.set(self.POS_REV.get(self.cfg.get("overlay_pos", "top")))

        self.ov_entry = ctk.CTkEntry(r, font=self.f_body, height=36, corner_radius=10,
                                     fg_color=CARD2, border_color=BORDER,
                                     text_color=TXT, justify="center")
        self.ov_entry.insert(0, self.cfg.get("overlay_text", "MIC OFF"))
        self.ov_entry.pack(side="right", fill="x", expand=True, padx=(10, 0))
        self.ov_entry.bind("<Return>", lambda e: self._ov_text_changed())
        self.ov_entry.bind("<FocusOut>", lambda e: self._ov_text_changed())

    # ---------------------------------------------------------------- تبويب عام
    def _build_general(self, tab):
        self._title(tab, "السلوك")
        self._switch(tab, "ابدأ التطبيق والميك مكتوم", "start_muted")
        self._switch(tab, "شغّل التطبيق تلقائياً مع ويندوز", "run_at_startup",
                     command=self._startup_changed)
        self._switch(tab, "زر الإغلاق يبقيه يعمل في الخلفية", "close_to_tray")
        self._switch(tab, "الوضع الخفي: بدون أيقونة في شريط المهام", "hide_tray",
                     command=self._hide_tray_changed)

        self.gen_hint = ctk.CTkLabel(
            tab, text=ar("في الوضع الخفي: افتح اختصار التطبيق مرة أخرى لإظهار النافذة."),
            font=self.f_small, text_color=MUT, anchor="e", wraplength=440,
        )
        self.gen_hint.pack(fill="x", padx=16, pady=(8, 10))

        self._title(tab, "الإصدار والتحديثات")
        vrow = ctk.CTkFrame(tab, fg_color="transparent")
        vrow.pack(fill="x", padx=16)
        ctk.CTkButton(vrow, text=ar("تحقق الآن"), width=110, height=34,
                      corner_radius=10, font=self.f_body, fg_color=CARD2,
                      hover_color=BORDER,
                      command=lambda: self._check_update(True)).pack(side="left")
        ctk.CTkLabel(vrow, text=f"SRT MUTE  v{VERSION}", font=self.f_mono,
                     text_color=TXT).pack(side="right")
        self.upd_status = ctk.CTkLabel(tab, text="", font=self.f_small,
                                       text_color=MUT, anchor="e")
        self.upd_status.pack(fill="x", padx=16, pady=(6, 12))

        ctk.CTkButton(tab, text=ar("إنهاء التطبيق تماماً"), height=40, corner_radius=10,
                      font=self.f_body, fg_color="transparent", border_width=1,
                      border_color=RED, text_color=RED, hover_color="#2a1417",
                      command=self.request_quit).pack(fill="x", padx=16, pady=(0, 14))

    # ------------------------------------------------------------------ أحداث
    def _toast(self, text="تم الحفظ"):
        try:
            self.toast_lbl.configure(text=ar(text), text_color=GRN)
            self.root.after(1800, lambda: self.toast_lbl.configure(
                text=ar("التغييرات تُحفظ تلقائياً"), text_color=MUT))
        except Exception:
            pass

    def _ov_text_changed(self):
        txt = self.ov_entry.get().strip() or "MIC OFF"
        if txt != self.cfg.get("overlay_text"):
            self.cfg["overlay_text"] = txt
            save_config(self.cfg)
            self._build_overlay(rebuild=True)
            self._toast()

    def _pos_changed(self, display):
        self.cfg["overlay_pos"] = self.POS_MAP.get(display, "top")
        save_config(self.cfg)
        self._build_overlay(rebuild=True)
        self._toast()

    def _mode_changed(self, display):
        self.cfg["mode"] = self.MODE_MAP.get(display, "toggle")
        save_config(self.cfg)
        self._register_hotkeys()
        self._update_chips()
        self._toast()

    def _startup_changed(self):
        want = bool(self.cfg.get("run_at_startup"))
        if not set_run_at_startup(want):
            self.cfg["run_at_startup"] = not want
            save_config(self.cfg)
            self._toast("تعذّر تعديل التشغيل التلقائي")

    def _hide_tray_changed(self):
        if self.cfg.get("hide_tray"):
            if self.tray:
                self.tray.shutdown()
                self.tray = None
        elif self.tray is None:
            self.tray = Tray(self.engine, self)
            self.tray.start()

    # ------------------------------------------------------------- الأزرار
    def _refresh_hk_labels(self):
        self.hk1_lbl.configure(text=(self.cfg.get("hotkey") or "—").upper())
        self.hk2_lbl.configure(text=(self.cfg.get("hotkey2") or "—").upper())

    def _capture(self, key):
        if self._capturing:
            return
        self._capturing = True
        self._capture_done = False
        self._capture_key = key
        self.cap_lbl.configure(text=ar("اضغط الزر الذي تريده الآن…"))
        self.hk1_btn.configure(state="disabled")
        self.hk2_btn.configure(state="disabled")
        self._unregister_hotkeys()

        def worker():
            combo = None
            try:
                combo = keyboard.read_hotkey(suppress=False)
            except Exception:
                traceback.print_exc()
            self._capture_result = combo
            self._capture_done = True

        threading.Thread(target=worker, daemon=True).start()

    def _finish_capture(self):
        combo = self._capture_result
        self._capturing = False
        self.cap_lbl.configure(text="")
        self.hk1_btn.configure(state="normal")
        self.hk2_btn.configure(state="normal")
        if combo and combo.lower() not in ("esc", "escape"):
            self.cfg[self._capture_key] = combo.lower()
            save_config(self.cfg)
            self._refresh_hk_labels()
            self._update_chips()
            self._toast("تم تعيين الزر")
        self._register_hotkeys()

    def _clear_hk2(self):
        self.cfg["hotkey2"] = ""
        save_config(self.cfg)
        self._refresh_hk_labels()
        self._register_hotkeys()
        self._toast()

    def _unregister_hotkeys(self):
        try:
            keyboard.unhook_all()
        except Exception:
            pass

    def _register_hotkeys(self):
        self._unregister_hotkeys()
        hk1 = self.cfg.get("hotkey") or ""
        hk2 = self.cfg.get("hotkey2") or ""
        mode = self.cfg.get("mode", "toggle")
        single = hk1 and "+" not in hk1
        try:
            if mode == "hold" and single:
                keyboard.on_press_key(hk1, lambda e: self.engine.mute(), suppress=False)
                keyboard.on_release_key(hk1, lambda e: self.engine.unmute(), suppress=False)
            elif hk1:
                keyboard.add_hotkey(hk1, self.engine.toggle, suppress=False)
            if hk2:
                keyboard.add_hotkey(hk2, self.engine.toggle, suppress=False)
        except Exception:
            traceback.print_exc()
            self.cap_lbl.configure(
                text=ar("تعذّر تسجيل الزر — شغّل التطبيق كمسؤول."))
        try:
            if mode == "hold" and not single:
                self.mode_hint.configure(
                    text=ar("هذا الوضع يحتاج زراً واحداً فقط، لا تركيبة أزرار."))
            else:
                self.mode_hint.configure(text="")
        except Exception:
            pass

    # ------------------------------------------------------------ التحديثات
    def _check_update(self, manual=False):
        if manual:
            try:
                self.upd_status.configure(text=ar("جارٍ التحقق…"), text_color=MUT)
            except Exception:
                pass

        def worker():
            res = check_for_update()
            self._update_result = (res, manual)
            self._update_dirty = True

        threading.Thread(target=worker, daemon=True).start()

    def _show_update(self, version):
        self.upd_lbl.configure(
            text=f"v{version}   " + ar("تحديث جديد متوفر"))
        try:
            self.upd_bar.pack(fill="x", padx=18, pady=(2, 0), before=self.hero)
        except Exception:
            self.upd_bar.pack(fill="x", padx=18, pady=(2, 0))

    def _do_update(self):
        if not self._update_url:
            return
        self.upd_btn.configure(state="disabled", text=ar("جارٍ التنزيل…"))
        url = self._update_url

        def worker():
            ok, err = download_and_launch_update(
                url, lambda pct: setattr(self, "_dl_pct", pct))
            self._update_dl = (ok, err)
            self._update_dl_done = True

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------- الأجهزة
    def refresh_devices(self):
        self.engine.list_devices(self._devices_ready)

    def _devices_ready(self, rows):
        self._device_rows = rows
        self._devices_dirty = True

    def _render_devices(self):
        for w in self.dev_box.winfo_children():
            w.destroy()
        self._dev_vars, self._dev_dots = {}, {}
        if not self._device_rows:
            ctk.CTkLabel(self.dev_box, text=ar("لم أجد أي ميكروفون فعّال"),
                         font=self.f_body, text_color="#e07b7b").pack(pady=14)
            return
        chosen = self.cfg.get("devices") or []
        for dev_id, name, muted in self._device_rows:
            var = tk.BooleanVar(value=(dev_id in chosen))
            self._dev_vars[dev_id] = var
            row = ctk.CTkFrame(self.dev_box, fg_color="transparent")
            row.pack(fill="x", pady=3, padx=4)
            dot = ctk.CTkLabel(row, text="●", font=self.f_body,
                               text_color=RED if muted else GRN, width=16)
            dot.pack(side="right", padx=(6, 2))
            self._dev_dots[dev_id] = dot
            ctk.CTkSwitch(
                row, text=name, variable=var, font=self.f_small, text_color=TXT,
                progress_color=ACC, fg_color="#2a3348", switch_width=38,
                switch_height=20, command=self._devices_changed,
            ).pack(side="right")

    def _devices_changed(self):
        self.cfg["devices"] = [i for i, v in self._dev_vars.items() if v.get()]
        save_config(self.cfg)
        self.engine.refresh()
        self._toast()

    def _paint_dots(self, muted):
        chosen = self.cfg.get("devices") or []
        for dev_id, dot in self._dev_dots.items():
            if chosen and dev_id not in chosen:
                continue
            try:
                dot.configure(text_color=RED if muted else GRN)
            except Exception:
                pass

    # ------------------------------------------------------------- الشريط
    def _build_overlay(self, rebuild=False):
        if rebuild and self.overlay_win is not None:
            try:
                self.overlay_win.destroy()
            except Exception:
                pass
            self.overlay_win = None
            self._overlay_shown = False
        if self.overlay_win is not None:
            return
        try:
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            try:
                win.attributes("-alpha", 0.93)
            except Exception:
                pass
            frame = tk.Frame(win, bg=RED)
            frame.pack()
            tk.Label(frame, text=self.cfg.get("overlay_text", "MIC OFF"),
                     bg=RED, fg="white", font=("Segoe UI", 13, "bold"),
                     padx=24, pady=7).pack()
            win.update_idletasks()
            w = max(win.winfo_reqwidth(), frame.winfo_reqwidth())
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            y = 10 if self.cfg.get("overlay_pos", "top") == "top" else sh - 95
            self._overlay_geo = f"+{(sw - w) // 2}+{y}"
            win.geometry(self._overlay_geo)
            win.withdraw()
            self.overlay_win = win
        except Exception:
            traceback.print_exc()
            self.overlay_win = None

    def _sync_overlay(self, muted):
        if not self.cfg.get("overlay"):
            if self._overlay_shown and self.overlay_win:
                self.overlay_win.withdraw()
                self._overlay_shown = False
            return
        self._build_overlay()
        win = self.overlay_win
        if not win:
            return
        try:
            if muted and not self._overlay_shown:
                win.deiconify()
                win.geometry(getattr(self, "_overlay_geo", ""))
                win.attributes("-topmost", True)
                self._overlay_shown = True
            elif not muted and self._overlay_shown:
                win.withdraw()
                self._overlay_shown = False
        except Exception:
            pass

    # ------------------------------------------------------------- التحديث
    def _engine_changed(self, muted, count):
        self._state = (muted, count)
        self._state_dirty = True

    def _update_chips(self):
        muted, count = self._state
        self.chip_key.configure(text=(self.cfg.get("hotkey") or "—").upper())
        self.chip_mode.configure(
            text=ar("أثناء الضغط" if self.cfg.get("mode") == "hold" else "تبديل"))
        self.chip_dev.configure(text=str(count))

    def _poll(self):
        if self._state_dirty:
            self._state_dirty = False
            muted, count = self._state
            self.hero_lbl.configure(text=ar("الميك مكتوم" if muted else "الميك مفتوح"))
            self.hero_dot.configure(text_color=RED if muted else GRN)
            self.hero_sub.configure(
                text=ar("كل الميكروفونات تحت التحكم" if count
                        else "لا يوجد ميكروفون متصل"))
            self.hero_btn.configure(
                text=ar("اضغط للفتح" if muted else "اضغط للكتم"),
                fg_color=GRN if muted else RED,
                hover_color=GRNH if muted else REDH,
            )
            self._update_chips()
            if self.tray:
                self.tray.update(muted, count)
            self._sync_overlay(muted)
            self._paint_dots(muted)

        if self._devices_dirty:
            self._devices_dirty = False
            self._render_devices()
            self._paint_dots(self._state[0])

        if self._update_dirty:
            self._update_dirty = False
            res, manual = self._update_result
            if res:
                version, url = res
                self._update_url = url
                self._show_update(version)
                self.upd_status.configure(
                    text=f"v{version}   " + ar("يوجد إصدار أحدث"),
                    text_color=GRN)
            elif manual:
                self.upd_status.configure(text=ar("أنت على آخر إصدار ✓"),
                                          text_color=GRN)

        if self._update_dl_done:
            self._update_dl_done = False
            ok, err = self._update_dl
            if ok:
                self.upd_lbl.configure(text=ar("يبدأ المثبّت الآن…"))
                self.root.after(1200, self._quit)
                return
            self.upd_btn.configure(state="normal", text=ar("حدّث الآن"))
            self.upd_lbl.configure(text=ar("تعذّر التنزيل — حمّله من الموقع"))
            print("[SRT MUTE] update download failed:", err)
        elif self.upd_btn.cget("state") == "disabled" and self._dl_pct:
            self.upd_btn.configure(text=f"{self._dl_pct}%")

        if self._capturing and self._capture_done:
            self._capture_done = False
            self._finish_capture()

        if self._pending_show:
            self._pending_show = False
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            except Exception:
                pass

        if self._pending_quit:
            self._quit()
            return

        self.root.after(150, self._poll)

    # --------------------------------------------------------------- خارجي
    def _listen_singleton(self, srv):
        while True:
            try:
                conn, _ = srv.accept()
                try:
                    conn.recv(16)
                finally:
                    conn.close()
                self._pending_show = True
            except Exception:
                break

    def request_show(self):
        self._pending_show = True

    def request_quit(self):
        self._pending_quit = True

    def _hide_to_background(self):
        self.root.withdraw()

    def _on_close(self):
        if self.cfg.get("close_to_tray", True):
            self.root.withdraw()
        else:
            self._quit()

    def _quit(self):
        self._unregister_hotkeys()
        self.engine.stop()
        if self.tray:
            self.tray.shutdown()
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        self._refresh_hk_labels()
        self.root.mainloop()


def main():
    sock = claim_singleton()
    if sock is None:
        print(f"[{APP_NAME}] التطبيق يعمل بالفعل — تم إظهار نافذته.")
        return
    App(sock).run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        try:
            input("\nحدث خطأ. اضغط Enter للإغلاق...")
        except Exception:
            pass
        sys.exit(1)

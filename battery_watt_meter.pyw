import tkinter as tk
from tkinter import ttk, colorchooser, font
import subprocess
import threading
import time
import json
import os
import sys
import ctypes
import ctypes.wintypes

# ── System tray via pystray ──────────────────────────────────────────────
try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False

# ── Config ───────────────────────────────────────────────────────────────
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
TRANSPARENT_KEY = "#010101"
APP_NAME = "WattWatch"

DEFAULT_CONFIG = {
    "font_family": "Segoe UI",
    "font_size": 52,
    "font_bold": True,
    "text_color": "#ffffff",
    "charging_color": "#00ff88",
    "discharging_color": "#ffaa00",
    "full_color": "#4488ff",
    "transparent_bg": True,
    "overlay_alpha": 0.92,
    "poll_interval": 2,
    "overlay_enabled": True,
    "auto_show_on_charge": True,
    "start_minimized": True,
    "run_at_startup": False,
    "x": None,
    "y": None,
}

# ── WMI Reader ───────────────────────────────────────────────────────────
def get_battery_watts():
    ps = "$b=Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus; Write-Output \"$($b.ChargeRate) $($b.Voltage) $($b.Charging) $($b.Discharging) $($b.PowerOnline)\""
    try:
        r = subprocess.run(["powershell","-NoProfile","-Command",ps], capture_output=True,text=True,timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        p = r.stdout.strip().split()
        cr, vo = int(p[0]), int(p[1])
        ch, dch, po = p[2].lower()=="true", p[3].lower()=="true", p[4].lower()=="true"
        return (cr * vo) / 1_000_000, ch, dch, po
    except:
        return None, None, None, None

# ── Taskbar icon hide/show via ctypes ───────────────────────────────────
def hide_console():
    try:
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    except:
        pass

# ─── BatteryApp ───────────────────────────────────────────────────────────
class BatteryApp:
    def __init__(self):
        self.cfg = self.load_cfg()
        self.root = tk.Tk()
        self.root.withdraw()
        self.overlay_win = None
        self.ov_label = None
        self.running = True
        self.poll_thread = None
        self.menu_open = False
        self._was_charging = False
        self.tray_icon = None

        hide_console()
        self.setup_startup()
        self.build_settings()

        if not HAS_TRAY:
            self.status_lbl.configure(text="Install: pip install pystray Pillow", foreground="#ffaa00")

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.mainloop()

    def load_cfg(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE) as f:
                    return {**DEFAULT_CONFIG, **json.load(f)}
            except:
                pass
        return DEFAULT_CONFIG.copy()

    def save_cfg(self):
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.cfg, f, indent=2)
        except:
            pass

    def setup_startup(self):
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        exe = os.path.abspath(sys.argv[0])
        if getattr(sys, 'frozen', False):
            exe = sys.executable
        try:
            key = ctypes.wintypes.HKEY()
            ctypes.windll.advapi32.RegOpenKeyExW(ctypes.wintypes.HKEY_CURRENT_USER, key_path, 0, 0x20006, ctypes.byref(key))
            if self.cfg["run_at_startup"]:
                ctypes.windll.advapi32.RegSetValueExW(key, APP_NAME, 0, 1, exe, len(exe)*2)
            else:
                ctypes.windll.advapi32.RegDeleteValueW(key, APP_NAME)
            ctypes.windll.advapi32.RegCloseKey(key)
        except:
            pass

    # ── Settings UI ──────────────────────────────────────────────────────
    def build_settings(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.root.title(f"{APP_NAME} Settings")
        self.root.geometry("440x660")
        self.root.resizable(False, False)
        self.root.configure(bg="#121212")

        fg, bg, entry_bg = "#e0e0e0", "#121212", "#1e1e1e"
        self.root.option_add("*Font", ("Segoe UI", 10))
        self.root.option_add("*Background", bg)
        self.root.option_add("*Foreground", fg)

        s = ttk.Style()
        s.theme_use("clam")
        for w in ["TFrame","TLabel","TButton","TScale","TCheckbutton","TRadiobutton","TEntry"]:
            s.configure(w, background=bg, foreground=fg)
        s.configure("TButton", background="#2a2a2a", borderwidth=0)
        s.map("TButton", background=[("active", "#3a3a3a")])
        s.configure("TScale", troughcolor="#333", slidercolor="#00ff88")
        s.configure("TCheckbutton", focusthroughcolor="none", focuscolor="none")
        s.map("TCheckbutton", background=[("active", bg)])
        s.configure("TEntry", fieldbackground=entry_bg, borderwidth=1)

        def add_row(parent, label, builder, row):
            f = ttk.Frame(parent)
            f.grid(row=row, column=0, sticky="ew", padx=20, pady=4)
            ttk.Label(f, text=label, width=24, anchor="w").pack(side="left")
            w = builder(f)
            w.pack(side="right", fill="x", expand=True)
            return w

        main = ttk.Frame(self.root)
        main.pack(fill="both", expand=True, padx=0, pady=10)

        ttk.Label(main, text=APP_NAME, font=("Segoe UI", 14, "bold"), foreground="#00ff88").grid(row=0, column=0, pady=(0,12))

        # ── Behaviour ──
        self.var_enabled = tk.BooleanVar(value=self.cfg["overlay_enabled"])
        add_row(main, "Enable Overlay", lambda f: ttk.Checkbutton(f, variable=self.var_enabled, text="Show floating watt number"), 1)

        self.var_auto = tk.BooleanVar(value=self.cfg["auto_show_on_charge"])
        add_row(main, "Auto-Show on Charge", lambda f: ttk.Checkbutton(f, variable=self.var_auto, text="Only appear when charging starts"), 2)

        self.var_minimized = tk.BooleanVar(value=self.cfg["start_minimized"])
        add_row(main, "Start Minimized", lambda f: ttk.Checkbutton(f, variable=self.var_minimized, text="No window on launch"), 3)

        self.var_startup = tk.BooleanVar(value=self.cfg["run_at_startup"])
        add_row(main, "Run at Windows Startup", lambda f: ttk.Checkbutton(f, variable=self.var_startup, text="Auto-start with Windows"), 4)

        # ── Font ──
        flist = sorted([f for f in font.families() if not f.startswith("@")])
        try: fi = flist.index(self.cfg["font_family"])
        except: fi = flist.index("Segoe UI") if "Segoe UI" in flist else 0
        self.var_font = tk.StringVar(value=self.cfg["font_family"])
        add_row(main, "Font Family", lambda f: ttk.Combobox(f, textvariable=self.var_font, values=flist, state="readonly", width=28), 5)

        self.var_fsize = tk.IntVar(value=self.cfg["font_size"])
        def fsize_builder(f):
            sf = ttk.Frame(f)
            ttk.Scale(sf, from_=16, to=120, variable=self.var_fsize, orient="horizontal").pack(side="left", fill="x", expand=True)
            ttk.Label(sf, textvariable=self.var_fsize, width=3).pack(side="left")
            return sf
        add_row(main, "Font Size", fsize_builder, 6)

        self.var_bold = tk.BooleanVar(value=self.cfg["font_bold"])
        add_row(main, "Font Bold", lambda f: ttk.Checkbutton(f, variable=self.var_bold, text="Bold"), 7)

        # ── Colors ──
        self.var_txt = tk.StringVar(value=self.cfg["text_color"])
        self.var_chg = tk.StringVar(value=self.cfg["charging_color"])
        self.var_dchg = tk.StringVar(value=self.cfg["discharging_color"])
        self.var_full = tk.StringVar(value=self.cfg["full_color"])

        def mk_picker(var, cfg_key):
            def builder(f):
                preview = tk.Label(f, width=4, height=1, relief="solid", bg=var.get())
                def pick():
                    c = colorchooser.askcolor(title="Pick Color", color=var.get())
                    if c[1]: var.set(c[1]); preview.configure(bg=c[1])
                preview.pack(side="left", padx=(0,6))
                return ttk.Button(f, text="Pick", command=pick)
            return builder

        add_row(main, "Text Color", mk_picker(self.var_txt, "text_color"), 8)
        add_row(main, "Charging Color", mk_picker(self.var_chg, "charging_color"), 9)
        add_row(main, "Discharging Color", mk_picker(self.var_dchg, "discharging_color"), 10)
        add_row(main, "Full/Plugged Color", mk_picker(self.var_full, "full_color"), 11)

        # ── Transparency ──
        self.var_trans = tk.BooleanVar(value=self.cfg["transparent_bg"])
        add_row(main, "Transparent BG", lambda f: ttk.Checkbutton(f, variable=self.var_trans, text="Only number visible, no background"), 12)

        self.var_alpha = tk.IntVar(value=int(self.cfg["overlay_alpha"]*100))
        def alpha_builder(f):
            sf = ttk.Frame(f)
            ttk.Scale(sf, from_=30, to=100, variable=self.var_alpha, orient="horizontal").pack(side="left", fill="x", expand=True)
            ttk.Label(sf, textvariable=self.var_alpha, width=3).pack(side="left")
            ttk.Label(sf, text="%").pack(side="left")
            return sf
        add_row(main, "Opacity %", alpha_builder, 13)

        self.var_poll = tk.IntVar(value=self.cfg["poll_interval"])
        add_row(main, "Poll Interval (s)", lambda f: ttk.Combobox(f, textvariable=self.var_poll, values=[1,2,3,5], state="readonly", width=8), 14)

        # Buttons
        bf = ttk.Frame(main)
        bf.grid(row=15, column=0, pady=(15,5))
        ttk.Button(bf, text="Save & Start Overlay", command=self.save_and_start).pack(side="left", padx=6)
        ttk.Button(bf, text="Save & Minimize", command=self.save_and_minimize).pack(side="left", padx=6)

        sf = ttk.Frame(main)
        sf.grid(row=16, column=0, pady=(5,0))
        self.status_lbl = ttk.Label(sf, text="", foreground="#888")
        self.status_lbl.pack()

        if self.cfg["start_minimized"] and not self.cfg.get("_first_show", True):
            self.root.withdraw()
        self.cfg["_first_show"] = False

    def save_settings(self):
        self.cfg["overlay_enabled"] = self.var_enabled.get()
        self.cfg["auto_show_on_charge"] = self.var_auto.get()
        self.cfg["start_minimized"] = self.var_minimized.get()
        self.cfg["run_at_startup"] = self.var_startup.get()
        self.cfg["font_family"] = self.var_font.get()
        self.cfg["font_size"] = self.var_fsize.get()
        self.cfg["font_bold"] = self.var_bold.get()
        self.cfg["text_color"] = self.var_txt.get()
        self.cfg["charging_color"] = self.var_chg.get()
        self.cfg["discharging_color"] = self.var_dchg.get()
        self.cfg["full_color"] = self.var_full.get()
        self.cfg["transparent_bg"] = self.var_trans.get()
        self.cfg["overlay_alpha"] = self.var_alpha.get() / 100
        self.cfg["poll_interval"] = self.var_poll.get()
        if self.overlay_win:
            try:
                self.cfg["x"] = self.overlay_win.winfo_x()
                self.cfg["y"] = self.overlay_win.winfo_y()
            except:
                pass
        self.setup_startup()
        self.save_cfg()

    def save_and_start(self):
        self.save_settings()
        self.start_overlay()
        self.root.withdraw()
        self.status_lbl.configure(text="Saved! Overlay running.", foreground="#00ff88")

    def save_and_minimize(self):
        self.save_settings()
        self.root.withdraw()
        self.status_lbl.configure(text="Saved! Minimized to background.", foreground="#00ff88")

    # ── Overlay ──
    def start_overlay(self):
        if self.overlay_win and self.overlay_win.winfo_exists():
            if self.cfg["overlay_enabled"]:
                self.overlay_win.deiconify()
            else:
                self.overlay_win.withdraw()
            return
        if not self.cfg["overlay_enabled"]:
            return
        self.create_overlay()
        if not self.poll_thread:
            self.poll_thread = threading.Thread(target=self.poll_loop, daemon=True)
            self.poll_thread.start()

    def create_overlay(self):
        w = tk.Toplevel(self.root)
        self.overlay_win = w
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", self.cfg["overlay_alpha"])

        use_trans = self.cfg["transparent_bg"]
        bg = TRANSPARENT_KEY if use_trans else "#0d0d0d"
        w.configure(bg=bg)
        if use_trans:
            w.attributes("-transparentcolor", TRANSPARENT_KEY)

        fs = self.cfg["font_size"]
        fw = "bold" if self.cfg["font_bold"] else "normal"
        fn = (self.cfg["font_family"], fs, fw)

        self.ov_label = tk.Label(w, text="-- W", font=fn, fg=self.cfg["text_color"], bg=bg)
        self.ov_label.pack(padx=14, pady=8)

        w.update_idletasks()
        rw = self.ov_label.winfo_reqwidth() + 28
        rh = self.ov_label.winfo_reqheight() + 16

        x, y = self.cfg["x"], self.cfg["y"]
        if x is None or y is None:
            x = w.winfo_screenwidth() - rw - 30
            y = 20
        w.geometry(f"{rw}x{rh}+{x}+{y}")

        for wi in [w, self.ov_label]:
            wi.bind("<Button-1>", self.start_drag)
            wi.bind("<B1-Motion>", self.do_drag)
            wi.bind("<Button-3>", self.overlay_menu)

        self.create_tray()

    def start_drag(self, e):
        self._dx, self._dy = e.x, e.y

    def do_drag(self, e):
        self.overlay_win.geometry(f"+{self.overlay_win.winfo_x()+e.x-self._dx}+{self.overlay_win.winfo_y()+e.y-self._dy}")

    def overlay_menu(self, e):
        if self.menu_open:
            return
        self.menu_open = True
        m = tk.Menu(self.overlay_win, tearoff=0, bg="#1e1e1e", fg="#e0e0e0", activebackground="#333", activeforeground="#fff", border=0, relief="flat")
        m.add_command(label="Show Settings", command=self.open_settings)
        m.add_separator()
        m.add_command(label="Hide Overlay", command=self.hide_overlay)
        m.add_separator()
        m.add_command(label=f"Quit {APP_NAME}", command=self.on_close)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu_open = False

    def hide_overlay(self):
        if self.overlay_win and self.overlay_win.winfo_exists():
            self.overlay_win.withdraw()

    def open_settings(self):
        self.root.deiconify()
        self.build_settings()

    # ── System Tray ──
    def create_tray(self):
        if not HAS_TRAY:
            return
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except:
                pass

        img = Image.new('RGBA', (32, 32), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse([2, 2, 30, 30], fill=(0, 255, 136, 255))
        draw.text((10, 6), "W", fill=(0, 0, 0, 255))

        def on_show(icon, item):
            if self.overlay_win and self.overlay_win.winfo_exists():
                self.overlay_win.deiconify()

        def on_hide(icon, item):
            self.hide_overlay()

        def on_settings(icon, item):
            self.root.after(0, self.open_settings)

        def on_quit(icon, item):
            self.root.after(0, self.on_close)

        menu = pystray.Menu(
            pystray.MenuItem("Show Overlay", on_show, default=True),
            pystray.MenuItem("Hide Overlay", on_hide),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Settings", on_settings),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"Quit {APP_NAME}", on_quit),
        )

        self.tray_icon = pystray.Icon(APP_NAME, img, APP_NAME, menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    # ── Polling ──
    def poll_loop(self):
        while self.running:
            w, ch, dch, po = get_battery_watts()
            if self.overlay_win and self.overlay_win.winfo_exists():
                self.overlay_win.after(0, self.update_ov, w, ch, dch, po)
                self.overlay_win.after(0, self.check_auto_show, ch)
            time.sleep(self.cfg["poll_interval"])

    def check_auto_show(self, charging):
        if not self.overlay_win or not self.overlay_win.winfo_exists():
            return
        if self.cfg["auto_show_on_charge"]:
            if charging and not self._was_charging:
                self.overlay_win.deiconify()
            elif not charging and self._was_charging:
                self.overlay_win.withdraw()
            self._was_charging = charging

    def update_ov(self, watts, charging, discharging, power_online):
        if not self.overlay_win or not self.overlay_win.winfo_exists():
            return

        if watts is None:
            txt, clr = "ERR", "#ff4444"
        elif charging:
            txt, clr = f"{watts:.1f}W", self.cfg["charging_color"]
        elif discharging:
            txt, clr = f"{watts:.1f}W", self.cfg["discharging_color"]
        else:
            txt, clr = ("FULL", self.cfg["full_color"]) if charging is not None else ("--", "#666")

        fs = self.cfg["font_size"]
        fw = "bold" if self.cfg["font_bold"] else "normal"
        self.ov_label.config(text=txt, fg=clr, font=(self.cfg["font_family"], fs, fw))

        self.overlay_win.update_idletasks()
        rw = self.ov_label.winfo_reqwidth() + 28
        rh = self.ov_label.winfo_reqheight() + 16
        self.overlay_win.geometry(f"{rw}x{rh}")

    # ── Cleanup ──
    def on_close(self):
        self.running = False
        try:
            if self.overlay_win and self.overlay_win.winfo_exists():
                self.cfg["x"] = self.overlay_win.winfo_x()
                self.cfg["y"] = self.overlay_win.winfo_y()
                self.save_cfg()
                self.overlay_win.destroy()
        except:
            pass
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except:
                pass
        self.root.destroy()

if __name__ == "__main__":
    BatteryApp()

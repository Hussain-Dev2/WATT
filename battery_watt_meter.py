import tkinter as tk
from tkinter import ttk, colorchooser, font
import subprocess
import threading
import time
import json
import os

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
TRANSPARENT_KEY = "#010101"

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
    "x": None,
    "y": None,
}

def get_battery_watts():
    ps = "$b=Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus; Write-Output \"$($b.ChargeRate) $($b.Voltage) $($b.Charging) $($b.Discharging) $($b.PowerOnline)\""
    try:
        r = subprocess.run(["powershell","-NoProfile","-Command",ps], capture_output=True,text=True,timeout=5)
        p = r.stdout.strip().split()
        cr, vo = int(p[0]), int(p[1])
        ch, dch, po = p[2].lower()=="true", p[3].lower()=="true", p[4].lower()=="true"
        watts = (cr * vo) / 1_000_000
        return watts, ch, dch, po
    except:
        return None, None, None, None

class BatteryApp:
    def __init__(self):
        self.cfg = self.load_cfg()
        self.root = tk.Tk()
        self.root.withdraw()
        self.overlay = None
        self.overlay_win = None
        self.running = True
        self.poll_thread = None
        self.menu_open = False
        self._was_charging = False
        self.build_settings()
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

    def build_settings(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.root.title("Battery Watt Meter")
        self.root.geometry("420x540")
        self.root.resizable(False, False)
        self.root.configure(bg="#121212")

        fg_main, bg_main, bg_entry = "#e0e0e0", "#121212", "#1e1e1e"
        self.root.option_add("*Font", ("Segoe UI", 10))
        self.root.option_add("*Background", bg_main)
        self.root.option_add("*Foreground", fg_main)
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TFrame", background=bg_main)
        s.configure("TLabel", background=bg_main, foreground=fg_main)
        s.configure("TButton", background="#2a2a2a", foreground=fg_main, borderwidth=0, focusthroughcolor="none", focuscolor="none")
        s.map("TButton", background=[("active", "#3a3a3a")])
        s.configure("TScale", background=bg_main, troughcolor="#333", slidercolor="#00ff88")
        s.configure("TCheckbutton", background=bg_main, foreground=fg_main, focusthroughcolor="none", focuscolor="none")
        s.map("TCheckbutton", background=[("active", bg_main)])
        s.configure("TRadiobutton", background=bg_main, foreground=fg_main)
        s.map("TRadiobutton", background=[("active", bg_main)])
        s.configure("TEntry", fieldbackground=bg_entry, foreground=fg_main, borderwidth=1)

        pad = {"padx": 20, "pady": 4}

        def add_row(parent, label, widget_builder, row):
            f = ttk.Frame(parent)
            f.grid(row=row, column=0, sticky="ew", padx=20, pady=5)
            ttk.Label(f, text=label, width=22, anchor="w").pack(side="left")
            w = widget_builder(f)
            w.pack(side="right", fill="x", expand=True)
            return w

        main = ttk.Frame(self.root)
        main.pack(fill="both", expand=True, padx=0, pady=10)

        title = ttk.Label(main, text="Battery Watt Meter", font=("Segoe UI", 14, "bold"), foreground="#00ff88")
        title.grid(row=0, column=0, pady=(0, 15))

        # Font family
        fonts = sorted([f for f in font.families() if not f.startswith("@") and not f.startswith("Terminal")])
        try:
            idx = fonts.index(self.cfg["font_family"])
        except:
            idx = fonts.index("Segoe UI") if "Segoe UI" in fonts else 0
        self.var_font = tk.StringVar(value=self.cfg["font_family"])
        def mk_font(f):
            return ttk.Combobox(f, textvariable=self.var_font, values=fonts, state="readonly", width=30)
        add_row(main, "Font Family", mk_font, 1)

        # Font size
        self.var_size = tk.IntVar(value=self.cfg["font_size"])
        def mk_size(f):
            sl = ttk.Scale(f, from_=16, to=120, variable=self.var_size, orient="horizontal")
            lbl = ttk.Label(f, textvariable=self.var_size, width=4)
            lbl.pack(side="left")
            return sl
        add_row(main, "Font Size", mk_size, 2)

        # Bold
        self.var_bold = tk.BooleanVar(value=self.cfg["font_bold"])
        def mk_bold(f):
            return ttk.Checkbutton(f, variable=self.var_bold, text="Bold")
        add_row(main, "Font Bold", mk_bold, 3)

        # Text color
        self.var_txt_color = tk.StringVar(value=self.cfg["text_color"])
        def mk_txt_color(f):
            btn = ttk.Button(f, text="Pick Color", command=self.pick_txt_color)
            preview = tk.Label(f, width=4, height=1, relief="solid", bg=self.cfg["text_color"])
            self.txt_preview = preview
            preview.pack(side="left", padx=(0,6))
            return btn
        add_row(main, "Text Color", mk_txt_color, 4)

        # Charging color
        self.var_chg_color = tk.StringVar(value=self.cfg["charging_color"])
        def mk_chg_color(f):
            btn = ttk.Button(f, text="Pick Color", command=self.pick_chg_color)
            preview = tk.Label(f, width=4, height=1, relief="solid", bg=self.cfg["charging_color"])
            self.chg_preview = preview
            preview.pack(side="left", padx=(0,6))
            return btn
        add_row(main, "Charging Color", mk_chg_color, 5)

        # Discharging color
        self.var_dchg_color = tk.StringVar(value=self.cfg["discharging_color"])
        def mk_dchg_color(f):
            btn = ttk.Button(f, text="Pick Color", command=self.pick_dchg_color)
            preview = tk.Label(f, width=4, height=1, relief="solid", bg=self.cfg["discharging_color"])
            self.dchg_preview = preview
            preview.pack(side="left", padx=(0,6))
            return btn
        add_row(main, "Discharging Color", mk_dchg_color, 6)

        # Full color
        self.var_full_color = tk.StringVar(value=self.cfg["full_color"])
        def mk_full_color(f):
            btn = ttk.Button(f, text="Pick Color", command=self.pick_full_color)
            preview = tk.Label(f, width=4, height=1, relief="solid", bg=self.cfg["full_color"])
            self.full_preview = preview
            preview.pack(side="left", padx=(0,6))
            return btn
        add_row(main, "Full/Plugged Color", mk_full_color, 7)

        # Transparent bg
        self.var_transparent = tk.BooleanVar(value=self.cfg["transparent_bg"])
        def mk_trans(f):
            return ttk.Checkbutton(f, variable=self.var_transparent, text="Transparent (only number visible)")
        add_row(main, "Transparent BG", mk_trans, 8)

        # Opacity
        self.var_alpha = tk.IntVar(value=int(self.cfg["overlay_alpha"] * 100))
        def mk_alpha(f):
            sl = ttk.Scale(f, from_=30, to=100, variable=self.var_alpha, orient="horizontal")
            lbl = ttk.Label(f, textvariable=self.var_alpha, width=3)
            lbl.pack(side="left")
            ttk.Label(f, text="%").pack(side="left")
            return sl
        add_row(main, "Opacity %", mk_alpha, 9)

        # Poll interval
        self.var_poll = tk.IntVar(value=self.cfg["poll_interval"])
        def mk_poll(f):
            return ttk.Combobox(f, textvariable=self.var_poll, values=[1,2,3,5], state="readonly", width=8)
        add_row(main, "Poll Interval (s)", mk_poll, 10)

        # Buttons
        btn_frame = ttk.Frame(main)
        btn_frame.grid(row=11, column=0, pady=(15,5))
        ttk.Button(btn_frame, text="Start Overlay", command=self.start_overlay).pack(side="left", padx=8)
        ttk.Button(btn_frame, text="Save Settings", command=self.save_settings).pack(side="left", padx=8)

        status_row = ttk.Frame(main)
        status_row.grid(row=12, column=0, pady=(5,0))
        self.status_lbl = ttk.Label(status_row, text="", foreground="#888")
        self.status_lbl.pack()

    def pick_color(self, var, preview):
        c = colorchooser.askcolor(title="Pick Color", color=var.get())
        if c[1]:
            var.set(c[1])
            preview.configure(bg=c[1])

    def pick_txt_color(self):
        self.pick_color(self.var_txt_color, self.txt_preview)
    def pick_chg_color(self):
        self.pick_color(self.var_chg_color, self.chg_preview)
    def pick_dchg_color(self):
        self.pick_color(self.var_dchg_color, self.dchg_preview)
    def pick_full_color(self):
        self.pick_color(self.var_full_color, self.full_preview)

    def save_settings(self):
        self.cfg["font_family"] = self.var_font.get()
        self.cfg["font_size"] = self.var_size.get()
        self.cfg["font_bold"] = self.var_bold.get()
        self.cfg["text_color"] = self.var_txt_color.get()
        self.cfg["charging_color"] = self.var_chg_color.get()
        self.cfg["discharging_color"] = self.var_dchg_color.get()
        self.cfg["full_color"] = self.var_full_color.get()
        self.cfg["transparent_bg"] = self.var_transparent.get()
        self.cfg["overlay_alpha"] = self.var_alpha.get() / 100
        self.cfg["poll_interval"] = self.var_poll.get()
        if self.overlay_win:
            x = self.overlay_win.winfo_x()
            y = self.overlay_win.winfo_y()
            self.cfg["x"] = x
            self.cfg["y"] = y
        self.save_cfg()
        self.status_lbl.configure(text="Settings saved!", foreground="#00ff88")
        self.root.after(2000, lambda: self.status_lbl.configure(text=""))

    def start_overlay(self):
        self.save_settings()
        if self.overlay_win and self.overlay_win.winfo_exists():
            return
        self.root.withdraw()
        self.create_overlay()
        if not self.poll_thread:
            self.poll_thread = threading.Thread(target=self.poll_loop, daemon=True)
            self.poll_thread.start()

    def create_overlay(self):
        self.overlay_win = tk.Toplevel(self.root)
        w = self.overlay_win
        w.overrideredirect(True)
        w.attributes("-topmost", True)

        alpha = self.cfg["overlay_alpha"]
        w.attributes("-alpha", alpha)

        use_transparent = self.cfg["transparent_bg"]
        bg = TRANSPARENT_KEY if use_transparent else "#0d0d0d"
        w.configure(bg=bg)

        if use_transparent:
            w.attributes("-transparentcolor", TRANSPARENT_KEY)

        fnt_size = self.cfg["font_size"]
        fnt_weight = "bold" if self.cfg["font_bold"] else "normal"
        fnt = (self.cfg["font_family"], fnt_size, fnt_weight)

        self.ov_label = tk.Label(w, text="-- W", font=fnt, fg=self.cfg["text_color"], bg=bg)
        self.ov_label.pack(padx=12, pady=6)

        w.update_idletasks()
        rw = self.ov_label.winfo_reqwidth() + 24
        rh = self.ov_label.winfo_reqheight() + 12

        x = self.cfg["x"]
        y = self.cfg["y"]
        if x is None or y is None:
            sw = w.winfo_screenwidth()
            x = sw - rw - 30
            y = 20

        w.geometry(f"{rw}x{rh}+{x}+{y}")

        w.bind("<Button-1>", self.start_drag)
        w.bind("<B1-Motion>", self.do_drag)
        w.bind("<Button-3>", self.show_context_menu)

        # update label bindings too for easier dragging
        self.ov_label.bind("<Button-1>", self.start_drag)
        self.ov_label.bind("<B1-Motion>", self.do_drag)
        self.ov_label.bind("<Button-3>", self.show_context_menu)

    def start_drag(self, e):
        self._dx = e.x
        self._dy = e.y

    def do_drag(self, e):
        x = self.overlay_win.winfo_x() + (e.x - self._dx)
        y = self.overlay_win.winfo_y() + (e.y - self._dy)
        self.overlay_win.geometry(f"+{x}+{y}")

    def show_context_menu(self, e):
        if self.menu_open:
            return
        self.menu_open = True
        menu = tk.Menu(self.overlay_win, tearoff=0, bg="#1e1e1e", fg="#e0e0e0",
                        activebackground="#333", activeforeground="#fff",
                        border=0, relief="flat")
        menu.add_command(label="Settings", command=self.open_settings)
        menu.add_separator()
        menu.add_command(label="Exit", command=self.on_close)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu_open = False

    def open_settings(self):
        self.root.deiconify()
        self.build_settings()

    def poll_loop(self):
        while self.running:
            w, ch, dch, po = get_battery_watts()
            if self.overlay_win and self.overlay_win.winfo_exists():
                self.overlay_win.after(0, self.update_ov, w, ch, dch, po)
            time.sleep(self.cfg["poll_interval"])

    def update_ov(self, watts, charging, discharging, power_online):
        if not self.overlay_win or not self.overlay_win.winfo_exists():
            return
        
        txt, clr = "-- W", "#666"
        if watts is None:
            txt, clr = "ERR", "#ff4444"
        elif charging:
            clr = self.cfg["charging_color"]
            txt = f"{watts:.1f} W"
        elif discharging:
            clr = self.cfg["discharging_color"]
            txt = f"{watts:.1f} W"
        else:
            clr = self.cfg["full_color"]
            txt = "0.0 W"

        fnt_sz = self.cfg["font_size"]
        fnt_weight = "bold" if self.cfg["font_bold"] else "normal"
        
        self.ov_label.config(
            text=txt, 
            fg=clr, 
            font=(self.cfg["font_family"], fnt_sz, fnt_weight)
        )

        self.overlay_win.update_idletasks()
        rw = self.ov_label.winfo_reqwidth() + 24
        rh = self.ov_label.winfo_reqheight() + 12
        self.overlay_win.geometry(f"{rw}x{rh}")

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
        self.root.destroy()

if __name__ == "__main__":
    BatteryApp()

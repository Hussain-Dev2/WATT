import tkinter as tk
import subprocess
import threading
import time
from collections import deque

# ══════════════════════════════════════════════════════════════
#  WMI DATA LAYER
# ══════════════════════════════════════════════════════════════

def run_ps(cmd: str) -> list[str]:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True, text=True, timeout=7
    )
    return r.stdout.strip().split()


def get_battery_info() -> dict:
    """
    Pull all battery data from Windows WMI / CIM.
    Returns a dict with these keys:
        watts         float|None   – charge/discharge power
        amps          float|None   – current in Amps
        voltage_v     float|None   – voltage in Volts
        percent       int|None     – 0-100 %
        current_mah   float|None   – mAh currently in battery
        full_cap_mah  float|None   – full-charge capacity in mAh
        design_mah    float|None   – design (factory) capacity in mAh
        drain_mah_hr  float|None   – mAh/hour drain (discharging only)
        charging      bool
        discharging   bool
        full          bool
        source        str          – 'wmi-exact' | 'estimated' | 'unknown'
    """
    info = dict(
        watts=None, amps=None, voltage_v=None,
        percent=None, current_mah=None,
        full_cap_mah=None, design_mah=None,
        drain_mah_hr=None,
        charging=False, discharging=False, full=False,
        source="unknown",
    )

    # ── 1. Win32_Battery — charge state + % (most compatible) ─────────────
    try:
        ps = """
        $b = Get-CimInstance -Namespace root/cimv2 -ClassName Win32_Battery
        if ($b) { Write-Output "$($b.EstimatedChargeRemaining) $($b.BatteryStatus)" }
        else     { Write-Output "NONE" }
        """
        p = run_ps(ps)
        if p and p[0] != "NONE":
            info["percent"] = int(p[0])
            bst = int(p[1])
            info["charging"]    = bst in (3,4,5,6,7,8,9)
            info["discharging"] = bst == 1
            info["full"]        = bst == 2
    except Exception:
        pass

    # ── 2. BatteryStatus — real-time mA + mV ──────────────────────────────
    try:
        ps = """
        $b = Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus
        if ($b) {
            $cr = if ($b.ChargeRate  -ne $null) { $b.ChargeRate  } else { 0 }
            $v  = if ($b.Voltage     -ne $null) { $b.Voltage     } else { 0 }
            $ch = if ($b.Charging    -ne $null) { $b.Charging    } else { $false }
            $dc = if ($b.Discharging -ne $null) { $b.Discharging } else { $false }
            Write-Output "$cr $v $ch $dc"
        } else { Write-Output "NONE" }
        """
        p = run_ps(ps)
        if p and p[0] != "NONE":
            cr_ma  = int(p[0])   # mA
            vol_mv = int(p[1])   # mV
            if not info["charging"] and not info["discharging"]:
                info["charging"]    = p[2].lower() == "true"
                info["discharging"] = p[3].lower() == "true"
            if vol_mv > 0:
                info["voltage_v"] = vol_mv / 1000.0
            if cr_ma > 0 and vol_mv > 0:
                info["amps"]   = cr_ma / 1000.0
                info["watts"]  = info["amps"] * info["voltage_v"]
                info["source"] = "wmi-exact"
                if info["discharging"]:
                    info["drain_mah_hr"] = float(cr_ma)   # mA == mAh/h
    except Exception:
        pass

    # ── 3. BatteryFullChargedCapacity — full cap in mWh ───────────────────
    try:
        ps = """
        $b = Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity
        if ($b) { Write-Output "$($b.FullChargedCapacity)" } else { Write-Output "NONE" }
        """
        p = run_ps(ps)
        if p and p[0] != "NONE":
            full_mwh = int(p[0])
            v = info["voltage_v"] or 11.1
            info["full_cap_mah"] = full_mwh / v
    except Exception:
        pass

    # ── 4. BatteryStaticData — design (factory) capacity in mWh ──────────
    try:
        ps = """
        $b = Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData
        if ($b) { Write-Output "$($b.DesignedCapacity)" } else { Write-Output "NONE" }
        """
        p = run_ps(ps)
        if p and p[0] != "NONE":
            design_mwh = int(p[0])
            v = info["voltage_v"] or 11.1
            info["design_mah"] = design_mwh / v
    except Exception:
        pass

    # ── 5. Current mAh = percent × full cap ───────────────────────────────
    if info["percent"] is not None and info["full_cap_mah"] is not None:
        info["current_mah"] = info["percent"] / 100.0 * info["full_cap_mah"]

    # ── 6. Fallback watts estimate ─────────────────────────────────────────
    if info["watts"] is None and info["discharging"]:
        info["watts"]  = 15.0
        info["source"] = "estimated"

    return info


# ══════════════════════════════════════════════════════════════
#  GUI
# ══════════════════════════════════════════════════════════════

BG = "#0d0d0d"

def lbl(parent, text, font, fg, **kw):
    return tk.Label(parent, text=text, font=font, fg=fg, bg=BG, **kw)


class BatteryOverlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Battery Watt Meter")
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.92)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)

        sw = self.root.winfo_screenwidth()
        self.root.geometry(f"258x240+{sw - 278}+20")

        # history for fallback drain calculation
        self._mah_hist: deque = deque(maxlen=60)

        self._build_ui()
        self._bind(self.root)

        threading.Thread(target=self._poll, daemon=True).start()
        self.root.mainloop()

    # ── UI builder ────────────────────────────────────────────────────────
    def _build_ui(self):
        PAD = dict(padx=16)

        # Title row
        self.lbl_title = lbl(self.root, "⚡ CHARGING", ("Consolas", 9, "bold"), "#00ff88")
        self.lbl_title.pack(pady=(8, 0))

        # Big watts
        self.lbl_watts = lbl(self.root, "-- W", ("Consolas", 30, "bold"), "#ffffff")
        self.lbl_watts.pack(pady=(0, 2))

        # ── Section: electrical ───────────────────────────────────────────
        self._section("ELECTRICAL")
        r1 = tk.Frame(self.root, bg=BG); r1.pack(fill="x", **PAD)
        lbl(r1, "Amps :", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_amps = lbl(r1, "-- A", ("Consolas", 8, "bold"), "#aaaaaa"); self.lbl_amps.pack(side="left", padx=(3,12))
        lbl(r1, "Volt :", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_volt = lbl(r1, "-- V", ("Consolas", 8, "bold"), "#aaaaaa"); self.lbl_volt.pack(side="left", padx=(3,0))

        # ── Section: mAh ─────────────────────────────────────────────────
        self._section("mAh CAPACITY")

        r2 = tk.Frame(self.root, bg=BG); r2.pack(fill="x", **PAD)
        lbl(r2, "Now  :", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_cur_mah = lbl(r2, "-- mAh", ("Consolas", 8, "bold"), "#aaaaaa"); self.lbl_cur_mah.pack(side="left", padx=(3,0))

        r3 = tk.Frame(self.root, bg=BG); r3.pack(fill="x", **PAD, pady=(2,0))
        lbl(r3, "Full :", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_full_mah = lbl(r3, "-- mAh", ("Consolas", 8, "bold"), "#aaaaaa"); self.lbl_full_mah.pack(side="left", padx=(3,12))
        lbl(r3, "Design:", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_design_mah = lbl(r3, "--", ("Consolas", 8), "#555555"); self.lbl_design_mah.pack(side="left", padx=(3,0))

        r4 = tk.Frame(self.root, bg=BG); r4.pack(fill="x", **PAD, pady=(2,0))
        lbl(r4, "Drain:", ("Consolas", 8), "#555555").pack(side="left")
        self.lbl_drain = lbl(r4, "-- mAh/hr", ("Consolas", 8, "bold"), "#ff8844"); self.lbl_drain.pack(side="left", padx=(3,8))
        self.lbl_drain_min = lbl(r4, "", ("Consolas", 8), "#666666"); self.lbl_drain_min.pack(side="left")

        # ── % bar ─────────────────────────────────────────────────────────
        self._section("")
        br = tk.Frame(self.root, bg=BG); br.pack(fill="x", **PAD, pady=(0,2))
        self.lbl_pct = lbl(br, " --%", ("Consolas", 8, "bold"), "#aaaaaa", width=5); self.lbl_pct.pack(side="left")
        self.cv = tk.Canvas(br, width=148, height=10, bg="#1a1a1a", highlightthickness=0); self.cv.pack(side="left", padx=(4,0))
        self.bar = self.cv.create_rectangle(0, 0, 0, 10, fill="#00ff88", width=0)

        self.lbl_status = lbl(self.root, "Reading...", ("Consolas", 7), "#444444")
        self.lbl_status.pack(pady=(2, 4))

    def _section(self, title):
        sep = tk.Frame(self.root, bg="#1e1e1e", height=1)
        sep.pack(fill="x", padx=8, pady=(5, 2))
        if title:
            lbl(self.root, title, ("Consolas", 7), "#333333").pack(anchor="w", padx=16)

    # ── Drag & close bindings ─────────────────────────────────────────────
    def _bind(self, w):
        w.bind("<Button-1>",  self._drag_start)
        w.bind("<B1-Motion>", self._drag_move)
        w.bind("<Button-3>",  lambda e: self.root.destroy())
        for c in w.winfo_children(): self._bind(c)

    def _drag_start(self, e):
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root-self._dx}+{e.y_root-self._dy}")

    # ── Polling ───────────────────────────────────────────────────────────
    def _poll(self):
        while True:
            info = get_battery_info()
            self.root.after(0, self._update, info)
            time.sleep(2)

    # ── mAh drain fallback (history slope) ───────────────────────────────
    def _calc_drain(self, cur_mah: float) -> float | None:
        now = time.time()
        self._mah_hist.append((now, cur_mah))
        if len(self._mah_hist) < 2:
            return None
        t0, m0 = self._mah_hist[0]
        t1, m1 = self._mah_hist[-1]
        dt_hr = (t1 - t0) / 3600.0
        if dt_hr < 10 / 3600:
            return None
        rate = (m0 - m1) / dt_hr
        return rate if rate > 0 else None

    # ── UI update ─────────────────────────────────────────────────────────
    def _update(self, info: dict):
        # Hard error guard
        if info["percent"] is None and info["watts"] is None:
            self.lbl_title.config(text="⚠ WMI ERROR", fg="#ff4444")
            self.lbl_watts.config(text="ERR", fg="#ff4444")
            self.lbl_status.config(text="Try: Run as Administrator", fg="#ff4444")
            self._bar(0, "#ff4444")
            return

        est = info["source"] == "estimated"

        # State colour & title
        if info["charging"]:
            sc, title = "#00ff88", "⚡ CHARGING"
        elif info["discharging"]:
            sc, title = "#ffaa00", "🔋 DISCHARGING"
        else:
            sc, title = "#4488ff", "✓ FULL / PLUGGED"
        self.lbl_title.config(text=title, fg=sc)

        # Watts
        if info["watts"] is not None:
            pre = "~" if est else ""
            wc  = sc if info["discharging"] else "#ffffff"
            self.lbl_watts.config(text=f"{pre}{info['watts']:.1f} W", fg=wc)
        else:
            self.lbl_watts.config(text="0.0 W", fg=sc)

        # Amps / Voltage
        self.lbl_amps.config(
            text=f"{info['amps']:.3f} A" if info["amps"] else "-- A",
            fg="#dddddd" if info["amps"] else "#444444")
        self.lbl_volt.config(
            text=f"{info['voltage_v']:.2f} V" if info["voltage_v"] else "-- V",
            fg="#dddddd" if info["voltage_v"] else "#444444")

        # mAh now
        cur  = info["current_mah"]
        full = info["full_cap_mah"]
        des  = info["design_mah"]

        self.lbl_cur_mah.config(
            text=f"{cur:.0f} mAh" if cur is not None else "-- mAh",
            fg="#cccccc" if cur else "#444444")

        self.lbl_full_mah.config(
            text=f"{full:.0f} mAh" if full is not None else "-- mAh",
            fg="#cccccc" if full else "#444444")

        self.lbl_design_mah.config(
            text=f"{des:.0f}" if des is not None else "--",
            fg="#555555")

        # Drain rate
        status_extra = ""
        if info["discharging"]:
            drain = info["drain_mah_hr"]
            if drain is None and cur is not None:
                drain = self._calc_drain(cur)
            elif cur is not None:
                self._mah_hist.append((time.time(), cur))

            if drain is not None and drain > 0:
                self.lbl_drain.config(text=f"{drain:.0f} mAh/hr", fg="#ff8844")
                self.lbl_drain_min.config(text=f"({drain/60:.1f}/min)", fg="#666666")
                if cur and drain > 0:
                    hrs = cur / drain
                    h, m = int(hrs), int((hrs % 1) * 60)
                    status_extra = f"  ~{h}h{m:02d}m left"
            else:
                self.lbl_drain.config(text="-- mAh/hr", fg="#555555")
                self.lbl_drain_min.config(text="")
        else:
            self._mah_hist.clear()
            self.lbl_drain.config(text="-- mAh/hr", fg="#555555")
            self.lbl_drain_min.config(text="")

        # % bar
        pct = info["percent"]
        if pct is not None:
            bc = "#00ff88" if pct > 50 else "#ffaa00" if pct > 20 else "#ff4444"
            self.lbl_pct.config(text=f" {pct:2d}%", fg=bc)
            self._bar(pct, bc)
        else:
            self.lbl_pct.config(text=" --%", fg="#555555")
            self._bar(0, "#333333")

        note = "~est  " if est else ""
        self.lbl_status.config(text=f"{note}Right-click: close{status_extra}", fg="#444444")

    def _bar(self, pct, color):
        w = int(148 * max(0, min(pct, 100)) / 100)
        self.cv.itemconfig(self.bar, fill=color)
        self.cv.coords(self.bar, 0, 0, w, 10)


if __name__ == "__main__":
    BatteryOverlay()
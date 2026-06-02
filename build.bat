@echo off
title Building WattWatch...
echo.
echo [1/4] Installing dependencies...
pip install pystray Pillow pyinstaller --quiet

echo.
echo [2/4] Creating default settings.json if missing...
if not exist settings.json (
    echo { > settings.json
    echo   "font_family": "Segoe UI", >> settings.json
    echo   "font_size": 52, >> settings.json
    echo   "font_bold": true, >> settings.json
    echo   "text_color": "#ffffff", >> settings.json
    echo   "charging_color": "#00ff88", >> settings.json
    echo   "discharging_color": "#ffaa00", >> settings.json
    echo   "full_color": "#4488ff", >> settings.json
    echo   "transparent_bg": true, >> settings.json
    echo   "overlay_alpha": 0.92, >> settings.json
    echo   "poll_interval": 2, >> settings.json
    echo   "x": null, >> settings.json
    echo   "y": null >> settings.json
    echo } >> settings.json
    echo    settings.json created.
) else (
    echo    settings.json already exists, skipping.
)

echo.
echo [3/4] Building WattWatch.exe ...
pyinstaller ^
  --onefile ^
  --noconsole ^
  --name "WattWatch" ^
  --add-data "settings.json;." ^
  battery_watt_meter.pyw

echo.
echo [4/4] Checking output...
if exist dist\WattWatch.exe (
    echo  SUCCESS! WattWatch.exe is ready in the dist\ folder.
    echo  You can now run dist\WattWatch.exe directly - no terminal needed.
) else (
    echo  BUILD FAILED. See errors above.
    echo  Common fixes:
    echo    - Make sure battery_watt_meter.pyw is in the same folder as this build.bat
    echo    - Run this bat file from INSIDE the project folder
    echo    - Try: Right-click build.bat ^> Run as Administrator
)

echo.
pause

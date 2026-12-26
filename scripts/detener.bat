@echo off
rem Detiene JARVIS: primero la isla (si no, vuelve a arrancar el núcleo) y luego el núcleo
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object CommandLine -like '*jarvis_lateral*' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do taskkill /pid %%p /f >nul 2>nul
echo JARVIS detenido.

@echo off
rem Arranca el núcleo de JARVIS (si no está corriendo) y abre la isla con la conversación.
cd /d "%~dp0"
title JARVIS

if not exist ".venv\Scripts\python.exe" (
  echo Preparando entorno por primera vez...
  python -m venv .venv || (echo Instala Python desde https://python.org & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
)
if not exist ".env" copy ".env.example" ".env" >nul

curl -s -o nul -m 2 http://127.0.0.1:8765/api/ping
if errorlevel 1 (
  start "" /b ".venv\Scripts\pythonw.exe" -m jarvis
  for /l %%i in (1,1,60) do (
    timeout /t 1 /nobreak >nul
    curl -s -o nul -m 1 http://127.0.0.1:8765/api/ping && goto listo
  )
)
:listo
rem La isla de arriba al centro, con la conversación abierta (si ya está, no se duplica)
start "" ".venv\Scripts\pythonw.exe" scripts\jarvis_lateral.pyw

@echo off
REM ---------------------------------------------------------------------------
REM Start ComfyUI:
REM   --listen 0.0.0.0  -> reachable from other computers on the LAN
REM                        (e.g. http://imagine.fief.lan:9443 once DNS resolves)
REM   --port 9443       -> listen port
REM   --auto-launch     -> open the default browser on this machine at startup
REM ---------------------------------------------------------------------------
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" main.py --listen 0.0.0.0 --port 9443 --auto-launch %*

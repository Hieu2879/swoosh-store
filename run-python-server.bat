@echo off
setlocal
cd /d "%~dp0"
set "SWOOSH_ROOT=%~dp0"
set "PYTHONUTF8=1"
set "SWOOSH_HOST=127.0.0.1"
set "SWOOSH_PORT=8000"

echo ================================================
echo        SWOOSH STORE - PYTHON SERVER
echo ================================================
echo Thu muc chay: %SWOOSH_ROOT%

if not exist "%SWOOSH_ROOT%store_server.py" (
  echo ERROR: Khong tim thay store_server.py trong:
  echo %SWOOSH_ROOT%
  pause
  exit /b 1
)
if not exist "%SWOOSH_ROOT%index.html" if not exist "%SWOOSH_ROOT%nike-store.html" (
  echo ERROR: Khong tim thay index.html hoac nike-store.html.
  echo Hay giai nen TOAN BO file ZIP vao cung mot thu muc.
  pause
  exit /b 1
)

where py >nul 2>&1
if not errorlevel 1 (
  py -3 store_server.py --host 127.0.0.1 --port 8000
) else (
  python store_server.py --host 127.0.0.1 --port 8000
)
pause

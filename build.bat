@echo off
setlocal
chcp 65001 >nul

echo ==========================================================
echo  OBS 4K Optimizer - Windows Executable Build (.exe)
echo ==========================================================
echo.

REM Bouwen moet vanuit de hoofdmap van de repository (app\dist ligt daar relatief aan).
set "ROOT=%~dp0"
pushd "%ROOT%"

if /i not "%OS%"=="Windows_NT" goto :not_windows
if not exist "app\dist\index.html" goto :build_frontend
goto :have_frontend

:build_frontend
echo [1/4] Frontend build ontbreekt - proberen npm run build uit te voeren...
where npm >nul 2>&1
if errorlevel 1 goto :no_npm
pushd "%ROOT%app"
call npm install
if errorlevel 1 (
  popd
  goto :npm_failed
)
call npm run build
if errorlevel 1 (
  popd
  goto :npm_failed
)
popd

:have_frontend
echo [1/4] Frontend build aanwezig: app\dist\index.html

set "PY=%ROOT%python_tool\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo [2/4] PyInstaller controleren...
"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 goto :install_pyinstaller
goto :run_pyinstaller

:install_pyinstaller
echo PyInstaller nog niet aanwezig in %PY% - installeren uit python_tool\requirements-dev.txt...
"%PY%" -m pip install -r python_tool\requirements-dev.txt
if errorlevel 1 goto :pip_failed

:run_pyinstaller
echo [3/4] Bouwen van dist\OBS4KOptimizer.exe met PyInstaller (--onefile)...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --name OBS4KOptimizer --paths python_tool --distpath dist --workpath build --add-data "app\dist;app/dist" --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --collect-submodules websockets --collect-submodules pydantic --collect-submodules obsws_python --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.lifespan.on --hidden-import uvicorn.lifespan.off --hidden-import fastapi --hidden-import starlette.responses --hidden-import starlette.staticfiles --hidden-import pydantic --hidden-import pydantic_core --hidden-import psutil --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32api --hidden-import win32com.client --hidden-import wmi python_tool\build_entry.py
if errorlevel 1 goto :pyinstaller_failed

echo [4/4] Verificatie van het gegenereerde .exe-bestand...
if not exist "%ROOT%dist\OBS4KOptimizer.exe" goto :exe_missing

"%PY%" -c "from pathlib import Path; p = Path(r'dist/OBS4KOptimizer.exe'); b = p.read_bytes()[:2]; assert b == b'MZ', 'Geen Windows PE bestand: %r' % (b,); print('PE header OK (MZ), grootte:', p.stat().st_size, 'bytes')"
if errorlevel 1 goto :not_pe

copy /y "%ROOT%README.md" "%ROOT%dist\README.md" >nul 2>&1
echo.
echo ==========================================================
echo  Build geslaagd: %ROOT%dist\OBS4KOptimizer.exe
echo  Dubbelklik op OBS4KOptimizer.exe om het dashboard te openen.
echo ==========================================================
echo.
popd
if not defined CI pause
exit /b 0

:not_windows
echo [FOUT] Deze build moet op Windows draaien. Gebruik een echte Windows-machine of GitHub Actions windows-latest.
popd
exit /b 1

:no_npm
echo [FOUT] npm is niet gevonden en app\dist\index.html bestaat niet.
popd
if not defined CI pause
exit /b 1

:npm_failed
echo [FOUT] Frontend build via npm is mislukt.
popd
if not defined CI pause
exit /b 1

:pip_failed
echo [FOUT] Kon PyInstaller niet installeren via pip.
popd
if not defined CI pause
exit /b 1

:pyinstaller_failed
echo.
echo [FOUT] PyInstaller build is mislukt.
popd
if not defined CI pause
exit /b 1

:exe_missing
echo [FOUT] dist\OBS4KOptimizer.exe niet gevonden na de build.
popd
if not defined CI pause
exit /b 1

:not_pe
echo [FOUT] Het bestand is geen geldige Windows PE executable.
popd
if not defined CI pause
exit /b 1

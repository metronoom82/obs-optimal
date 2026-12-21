@echo off
setlocal
chcp 65001 >nul

echo ==========================================================
echo  OBS 4K Optimizer - Windows Executable Build (.exe)
echo ==========================================================
echo.

set "ROOT=%~dp0"
pushd "%ROOT%"

REM Moet op Windows draaien (PyInstaller is geen cross-compiler).
if /i not "%OS%"=="Windows_NT" (
    echo [FOUT] Deze build moet op Windows draaien. Gebruik op Windows een echte Windows-Python,
    echo        of bouw via GitHub Actions op windows-latest.
    popd
    exit /b 1
)

set "PY=%ROOT%python_tool\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

REM 1. Zorg dat het frontend build aanwezig is (app\dist\index.html)
if not exist "app\dist\index.html" (
    echo [1/4] Frontend build ontbreekt - proberen 'npm run build' uit te voeren...
    where npm >nul 2>&1
    if errorlevel 1 (
        echo [FOUT] npm is niet gevonden en app\dist\index.html bestaat niet.
        echo Installeer Node.js of gebruik de kant-en-klare .exe uit het pakket.
        popd
        if not defined CI pause
        exit /b 1
    )
    pushd "%ROOT%app"
    call npm install
    if errorlevel 1 (
        echo [FOUT] npm install mislukt.
        popd
        popd
        if not defined CI pause
        exit /b 1
    )
    call npm run build
    set "BUILD_ERR=%errorlevel%"
    popd
    if not "%BUILD_ERR%"=="0" (
        echo [FOUT] npm run build is mislukt.
        popd
        if not defined CI pause
        exit /b 1
    )
) else (
    echo [1/4] Frontend build gevonden: app\dist\index.html
)

REM 2. Controleer / installeer PyInstaller en runtime-afhankelijkheden
echo [2/4] Dependencies en PyInstaller controleren...
"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller is nog niet geinstalleerd; requirements-dev.txt wordt geinstalleerd...
    "%PY%" -m pip install -r python_tool\requirements-dev.txt
    if errorlevel 1 (
        echo [FOUT] Kon PyInstaller niet installeren.
        popd
        if not defined CI pause
        exit /b 1
    )
)

REM 3. Bouw via build_entry.py met expliciete imports voor uvicorn, websockets en pywin32/wmi
echo [3/4] Bouwen van dist\OBS4KOptimizer.exe met PyInstaller (--onefile)...
set "PYI_ARGS=--noconfirm --clean --onefile --name OBS4KOptimizer --paths python_tool --add-data "app\dist;app/dist" --distpath dist --workpath build --specpath build --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --collect-submodules websockets --collect-submodules obsws_python --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.lifespan.on --hidden-import fastapi --hidden-import starlette.responses --hidden-import starlette.staticfiles --hidden-import pydantic --hidden-import psutil --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32api --hidden-import win32com.client"

if exist "python_tool\assets\icon.ico" (
    "%PY%" -m PyInstaller %PYI_ARGS% --icon "python_tool\assets\icon.ico" python_tool\build_entry.py
) else (
    "%PY%" -m PyInstaller %PYI_ARGS% python_tool\build_entry.py
)
set "PYI_ERR=%errorlevel%"

if not "%PYI_ERR%"=="0" (
    echo.
    echo [FOUT] PyInstaller build is mislukt (code %PYI_ERR%).
    popd
    if not defined CI pause
    exit /b 1
)

REM 4. Verificatie (MOET 'MZ' Windows PE zijn - geen Linux ELF!)
echo [4/4] Verificatie van het gegenereerde .exe-bestand...
if not exist "%ROOT%dist\OBS4KOptimizer.exe" (
    echo [FOUT] dist\OBS4KOptimizer.exe niet gevonden na de build.
    popd
    if not defined CI pause
    exit /b 1
)

"%PY%" -c "from pathlib import Path; p = Path(r'dist/OBS4KOptimizer.exe'); b = p.read_bytes()[:2]; assert b == b'MZ', f'Geen Windows PE bestand: {b}'; print('PE header OK (MZ), grootte:', p.stat().st_size, 'bytes')"
if errorlevel 1 (
    echo [FOUT] Het bestand is geen geldige Windows PE executable!
    popd
    if not defined CI pause
    exit /b 1
)

copy /y "%ROOT%README.md" "%ROOT%dist\README.md" >nul 2>&1
echo.
echo ==========================================================
echo  Build geslaagd: %ROOT%dist\OBS4KOptimizer.exe
echo  Dubbelklik op OBS4KOptimizer.exe om het dashboard te openen.
echo  (Geen Python of Node.js nodig om de .exe te draaien!)
echo ==========================================================
echo.

popd
if not defined CI pause
exit /b 0

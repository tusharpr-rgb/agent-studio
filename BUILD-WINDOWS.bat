@echo off
setlocal
cd /d "%~dp0"
echo === Agent Studio: Windows installer build ===
where node >nul 2>nul || (echo Node.js nahi mila. Chalao: winget install OpenJS.NodeJS.LTS & goto :fail)
set "PY=py -3.12"
%PY% --version >nul 2>nul || set "PY=python"
%PY% --version >nul 2>nul || (echo Python nahi mila. Chalao: winget install Python.Python.3.12 & goto :fail)

echo [1/4] Python environment
if not exist .venv\Scripts\python.exe %PY% -m venv .venv || goto :fail
.venv\Scripts\python.exe -m pip install -q -r backend\requirements.txt pyinstaller || goto :fail

echo [2/4] Engine
pushd backend
..\.venv\Scripts\python.exe build.py || goto :fail
popd

echo [3/4] Window packages
pushd app
call npm ci || goto :fail

echo [4/4] Installer
call npm run dist || goto :fail
popd

echo.
echo DONE. Installer yahan hai: app\release
start "" "%~dp0app\release"
pause
exit /b 0

:fail
echo.
echo BUILD FAILED. Upar wala error Claude ko bhejo (keys/passwords hata kar).
pause
exit /b 1

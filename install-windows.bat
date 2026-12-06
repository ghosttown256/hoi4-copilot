@echo off
rem HOI4 Co-Pilot - Copyright (c) 2026 ghosttown256
rem Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
rem HOI4 Co-Pilot installer for Windows: double-click this file.
rem It does the same as running "py scripts\install.py" in PowerShell from this folder.
setlocal
pushd "%~dp0"

set "PYTHON_CMD="
py -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py"
if defined PYTHON_CMD goto run

py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"
if defined PYTHON_CMD goto run

python -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=python"
if defined PYTHON_CMD goto run

echo Python 3.11 or newer was not found.
echo Install the newest Python from https://www.python.org/downloads/ and double-click this file again.
set "STATUS=1"
goto end

:run
%PYTHON_CMD% -X utf8 scripts\install.py %*
set "STATUS=%ERRORLEVEL%"

:end
echo.
rem Started by a double-click, the window would close before the result can be read.
rem A program that runs the installer sets HOI4_COPILOT_NO_PAUSE and is not kept waiting.
if not defined HOI4_COPILOT_NO_PAUSE pause
popd
exit /b %STATUS%

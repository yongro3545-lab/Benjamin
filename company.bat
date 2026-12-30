@echo off
setlocal
chcp 65001 >nul
title Jarvis - company PC (GitHub Copilot)
set "DIR=%~dp0"
set "J_HERE=%~dp0."
set "PY="
if exist "%DIR%.venv\Scripts\python.exe" set "PY=%DIR%.venv\Scripts\python.exe"
if defined PY goto ready
py -3.12 -V >nul 2>nul && set "PY=py"
if defined PY goto ready
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto ready
echo Python 3.12 is needed. Installing it with winget...
winget install -e --id Python.Python.3.12 --scope user
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto ready
echo.
echo BLOCKED: Python 3.12 could not be installed. Ask IT to allow it, or get it from
echo https://www.python.org/downloads/ and run this file again.
pause
exit /b 1
:ready
set "URL=https://raw.githubusercontent.com/yongro3545-lab/Benjamin/main/setup.pyw"
set "APP=%TEMP%\jarvis_setup.pyw"
if exist "%APP%" del "%APP%"
curl.exe -fsSL --max-time 40 -o "%APP%" %URL% 2>nul
if not exist "%APP%" powershell -NoProfile -Command "$p=[Net.WebRequest]::GetSystemWebProxy();$p.Credentials=[Net.CredentialCache]::DefaultCredentials;[Net.WebRequest]::DefaultWebProxy=$p;Invoke-WebRequest -UseBasicParsing -TimeoutSec 40 -Uri '%URL%' -OutFile '%APP%'" 2>nul
if not exist "%APP%" if exist "%DIR%setup.pyw" set "APP=%DIR%setup.pyw"
if exist "%APP%" goto run
echo.
echo BLOCKED: this PC cannot download from GitHub.
echo 1. Open https://github.com/yongro3545-lab/Benjamin in the browser.
echo 2. Code - Download ZIP, then unzip it.
echo 3. Run company.bat inside the unzipped folder.
pause
exit /b 1
:run
if "%PY%"=="py" (py -3.12 -X utf8 "%APP%" --do company-all) else ("%PY%" -X utf8 "%APP%" --do company-all)
echo.
pause

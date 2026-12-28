@echo off
setlocal
set PYW=
py -3.12 -V >nul 2>nul && goto ready
echo Python 3.12 is needed. Installing it with winget (python.org build)...
winget install -e --id Python.Python.3.12 --scope user
py -3.12 -V >nul 2>nul && goto ready
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if defined PYW goto ready
echo Could not install Python. Get Python 3.12 from https://www.python.org/downloads/ and run this again.
pause
exit /b 1
:ready
set "APP=%~dp0setup.pyw"
if exist "%APP%" goto run
set "APP=%TEMP%\jarvis_setup.pyw"
curl.exe -fsSL -o "%APP%" https://raw.githubusercontent.com/yongro3545-lab/Benjamin/main/setup.pyw || (echo Download failed. & pause & exit /b 1)
:run
if defined PYW (start "" "%PYW%" "%APP%") else (start "" pyw -3.12 "%APP%")

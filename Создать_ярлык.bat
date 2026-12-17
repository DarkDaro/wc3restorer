@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "TARGET=%~dp0Wc3Toolkit.bat"
if not exist "%TARGET%" (
    echo Не найден Wc3Toolkit.bat рядом с этим файлом.
    if /i not "%~1"=="--no-pause" pause
    exit /b 1
)

set "WORKDIR=%~dp0"
set "PYW="
for /f "delims=" %%i in ('pyw -3.14 -c "import sys;print(sys.executable)" 2^>nul') do set "PYW=%%i"
if not defined PYW for /f "delims=" %%i in ('pyw -c "import sys;print(sys.executable)" 2^>nul') do set "PYW=%%i"
if not defined PYW for /f "delims=" %%i in ('py -3.14 -c "import sys;print(sys.executable)" 2^>nul') do set "PYW=%%i"
if not defined PYW for /f "delims=" %%i in ('py -c "import sys;print(sys.executable)" 2^>nul') do set "PYW=%%i"
if not defined PYW for /f "delims=" %%i in ('where pythonw 2^>nul') do set "PYW=%%i"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $p = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Warcraft III Toolkit.lnk'; $s = $ws.CreateShortcut($p); $s.TargetPath = $env:TARGET; $s.WorkingDirectory = $env:WORKDIR; $s.Description = 'Warcraft III Toolkit'; if ($env:PYW) { $s.IconLocation = $env:PYW + ',0' }; $s.Save(); Write-Host $p"
if errorlevel 1 (
    echo [ОШИБКА] PowerShell не смог создать ярлык.
    if /i not "%~1"=="--no-pause" pause
    exit /b 1
)

if /i not "%~1"=="--no-pause" pause
exit /b 0

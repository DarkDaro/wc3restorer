@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Сначала pyw/py с 3.14, затем общий python из PATH.
set "CMD="
set "VER="

pyw -3.14 --version >nul 2>nul
if not errorlevel 1 set "CMD=pyw" & set "VER=-3.14"
if defined CMD goto run

py -3.14 --version >nul 2>nul
if not errorlevel 1 set "CMD=py" & set "VER=-3.14"
if defined CMD goto run

pyw --version >nul 2>nul
if not errorlevel 1 set "CMD=pyw" & set "VER="
if defined CMD goto run

py --version >nul 2>nul
if not errorlevel 1 set "CMD=py" & set "VER="
if defined CMD goto run

where python >nul 2>nul
if not errorlevel 1 set "CMD=python" & set "VER="
if defined CMD goto run

echo Python не найден. Установите Python 3.14 и пакеты:
echo py -3.14 -m pip install -r requirements.txt
pause
exit /b 1

:run
start "" %CMD% %VER% -m wc3restorer.gui
exit /b 0

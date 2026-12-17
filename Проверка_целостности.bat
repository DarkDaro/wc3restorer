@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PY="
py -3.14 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3.14"
if defined PY goto run
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto run
py --version >nul 2>nul
if not errorlevel 1 set "PY=py"
if defined PY goto run
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto run

echo [ОШИБКА] Python не найден.
pause
exit /b 2

:run
%PY% -u tools\integrity.py
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    echo Проверка целостности пройдена.
) else (
    echo Обнаружены ошибки целостности.
)
pause
exit /b %RC%

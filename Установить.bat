@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist "Wc3Toolkit.bat" (
    echo [ОШИБКА] Wc3Toolkit.bat не найден. Распакуйте проект целиком.
    pause
    exit /b 1
)
if not exist "manifest.sha256" (
    echo [ОШИБКА] manifest.sha256 не найден. Распакуйте проект целиком.
    pause
    exit /b 1
)

echo [1/4] Проверка Python...
set "PY="
py -3.14 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3.14"
if defined PY goto py_ok
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto py_ok
py --version >nul 2>nul
if not errorlevel 1 set "PY=py"
if defined PY goto py_ok
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto py_ok

echo [ОШИБКА] Python не найден. Установите Python 3.10+:
echo https://www.python.org/downloads/
echo При установке отметьте "Add python.exe to PATH".
pause
exit /b 2

:py_ok
%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ОШИБКА] Нужен Python 3.10 или новее.
    pause
    exit /b 2
)
%PY% --version

echo [2/4] Установка зависимостей...
%PY% -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить зависимости.
    pause
    exit /b 1
)

echo [3/4] Проверка целостности...
%PY% -u tools\integrity.py
if errorlevel 1 (
    echo [ОШИБКА] Файлы приложения не совпали с manifest.sha256.
    echo Установка остановлена. Скачайте проект заново.
    pause
    exit /b 1
)

echo [4/4] Создание ярлыка...
call "%~dp0Создать_ярлык.bat" --no-pause
if errorlevel 1 (
    echo [ОШИБКА] Не удалось создать ярлык.
    pause
    exit /b 1
)

echo.
echo Установка завершена.
echo Запуск: ярлык "Warcraft III Toolkit" на рабочем столе
echo или Wc3Toolkit.bat в папке проекта.
set "ANSW="
set /p "ANSW=Запустить сейчас? (Y/N): "
if /i "%ANSW%"=="Y" call "%~dp0Wc3Toolkit.bat"
endlocal

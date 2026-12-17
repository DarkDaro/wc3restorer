# Warcraft III Toolkit

Python-приложение для работы с картами Warcraft III. В одном окне две
вкладки с общим MPQ-ядром:

- **Restorer** — восстановление объектов и скрипта карты по SLK-данным;
- **Deprotector** — депротекция по схеме Xdep.

## Запуск

Из папки проекта:

```bat
Wc3Toolkit.bat
```

или напрямую:

```powershell
py -3.14 -m wc3restorer.gui
```

Для запуска нужен Python 3.14 и пакеты из `requirements.txt`:

```powershell
py -3.14 -m pip install -r requirements.txt
```

## Настройки

Приложение хранит настройки рядом с проектом (при сборке exe — рядом с
exe) в `wc3toolkit_config.json`:

- тема оформления;
- размер и положение окна;
- последняя открытая вкладка;
- пути карт, выходных файлов, рабочих папок и словарей;
- галочки Restorer и Deprotector;
- история путей (до 10 значений на поле).

Файл создаётся автоматически и не входит в репозиторий. Пример структуры:
`wc3toolkit_config.example.json`.

Сохранить настройки вручную: кнопка **Сохранить** в шапке или `Ctrl+S`.
Настройки также сохраняются при закрытии окна.

## Управление

- `Ctrl+1` / `Ctrl+2` — переключение вкладок;
- `Ctrl+A`, `Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Delete` — работа с полями;
- `×` рядом с полем — очистка;
- `▼` рядом с полем — история путей;
- карту `.w3x`/`.w3m` можно перетащить в окно.

## Структура

```text
wc3restorer/            Python-пакет, CLI и GUI
  gui.py                окно Restorer/Deprotector
  settings.py           конфиг и атомарная запись
  mpq.py, stormlib.py   чтение и запись MPQ
  xdep.py               порт Xdep
  recover/              восстановление карты
  script/               WTG/WCT и JASS
_vendor/StormLib.dll    библиотека MPQ (StormLib)
tools/                  вспомогательные CLI-инструменты
Wc3Toolkit.bat          запуск GUI
requirements.txt        зависимости Python
```

## Ограничения

- Windows x64: используется `StormLib.dll`;
- сборка в один `.exe` через PyInstaller отложена до готовности прогона;
- проверка карты в World Editor выполняется вручную;
- для Restorer нужна папка SLK-данных игры;
- для Deprotector по умолчанию включено «Не встраивать функции» — это
  надёжнее для больших карт.

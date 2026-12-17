# Warcraft III Toolkit

Python-инструмент для работы с картами Warcraft III (`.w3x` и `.w3m`):
разбор MPQ-архива, восстановление объектов и скрипта, депротекция карт.
В проекте есть графическая оболочка с вкладками **Restorer** и
**Deprotector**, а также CLI.

> Версия `0.1.0`. Инструмент проверен на ограниченном наборе карт;
> нестандартные карты и редкие ветки форматов могут требовать доработки.

## Возможности

- **Restorer** — распаковка карты, восстановление объектов по SLK-данным
  игры, пересборка `war3map.imp`, `war3mapUnits.doo` и при желании
  скрипта `war3map.wtg` / `war3map.wct` из `war3map.j`.
- **Deprotector** — восстановление карты по схеме X-deprotect:
  чтение MPQ, восстановление имён файлов по словарю, пересборка импортов
  и скрипта, опциональное встраивание функций и переименование.
- **Общее MPQ-ядро** — чтение и запись архивов через StormLib, работа с
  WTG/WCT, JASS, форматами `w3i`, `doo`, `imp`, `w3e` и `wts`.
- **GUI** — вкладки Restorer и Deprotector, drag-and-drop карты,
  редактирование и очистка полей, история путей, тёмная и светлая темы,
  журнал выполнения и защита от одновременного запуска двух задач.
- **CLI** — команды `info`, `list`, `extract`, `restore`, `xdep` и `split`.

## Требования

- Windows x64 — используется встроенная `_vendor/StormLib.dll`;
- Python 3.10+ (проверялось на Python 3.14);
- пакеты из `requirements.txt`.

## Установка и запуск

Скачайте или склонируйте проект целиком, затем из его папки запустите:

```bat
Установить.bat
```

Установщик проверит Python, установит зависимости из `requirements.txt`,
сверит файлы с `manifest.sha256` и создаст ярлык **Warcraft III Toolkit**
на рабочем столе. Приложение запускается с ярлыка или через
`Wc3Toolkit.bat`, без сборки `.exe`.

Ручная установка зависимостей:

```powershell
py -3.14 -m pip install -r requirements.txt
```

Запуск GUI:

```bat
Wc3Toolkit.bat
```

или напрямую:

```powershell
py -3.14 -m wc3restorer.gui
```

Батник сначала ищет `pyw`/`py` с Python 3.14, затем использует общий
Python из `PATH`. Ярлык можно пересоздать отдельно:

```bat
Создать_ярлык.bat
```

Проверка CLI:

```powershell
py -3.14 -m wc3restorer --help
```

## Проверка целостности

Файлы приложения сверяются по SHA-256 с манифестом `manifest.sha256`.
Запуск проверки:

```bat
Проверка_целостности.bat
```

или из терминала:

```powershell
py -3.14 tools\integrity.py
```

Проверяются исходники, батники, README, лицензии и `_vendor/StormLib.dll`.
Локальные файлы `wc3toolkit_config.json`, ярлыки и служебные папки в
манифест не входят. Если файлы намеренно менялись, пересоберите манифест:

```powershell
py -3.14 tools\make_manifest.py
```

Манифест защищает от случайных изменений и повреждений, но не заменяет
цифровую подпись: злоумышленник с доступом к папке может изменить и
файлы, и сам манифест.

## Подготовка данных

Для Deprotector желательно указать словарь имён файлов — `listfile.txt`.
Большой словарь в репозиторий не включён. Его можно положить в корень
проекта как `listfile.txt` или передать путь явно:

```powershell
py -3.14 -m wc3restorer xdep map.w3x out.w3x --dictionary path\to\listfile.txt
```

Для Restorer нужна папка SLK-данных игры (`--data` в CLI или поле
«Данные SLK» в GUI). В ней должны находиться файлы данных Warcraft III
(`UnitData.slk`, `UnitMetaData.slk` и другие).

Дополнительные пути можно задать переменными окружения:

| Переменная | Назначение |
|---|---|
| `WC3_TOOLKIT_LISTFILE` | путь к `listfile.txt` по умолчанию |
| `WC3_TOOLKIT_LISTFILES` | папка или список папок со словарями через `;` |
| `WC3_TOOLKIT_SLK_DATA` | папка SLK-данных для Restorer |
| `WC3RESTORER_STORMLIB` | путь к альтернативной `StormLib.dll` |

## Команды CLI

```powershell
# краткая информация об архиве
py -3.14 -m wc3restorer info map.w3x

# список файлов, в том числе в JSON
py -3.14 -m wc3restorer list map.w3x --json

# распаковать карту в папку
py -3.14 -m wc3restorer extract map.w3x extracted

# депротекция по схеме X-deprotect
py -3.14 -m wc3restorer xdep map.w3x out.w3x --dictionary path\to\listfile.txt

# восстановление с разбором скрипта
py -3.14 -m wc3restorer restore map.w3x out.w3x --data path\to\Data --script

# разложить war3map.j на шапку, globals и функции
py -3.14 -m wc3restorer split extracted\war3map.j split_out
```

Опции `xdep`, например `--no-inline`, `--no-script`, `--keep-als` и
`--listfile`, показываются в `py -3.14 -m wc3restorer xdep --help`.
По умолчанию Deprotector встраивает функции; в GUI для больших карт
включён более безопасный режим «Не встраивать функции». Для CLI этот
режим задаётся флагом `--no-inline`.

## Настройки GUI

Настройки хранятся рядом с проектом (рядом с `.exe` после сборки) в
`wc3toolkit_config.json` и не попадают в репозиторий:

- тема оформления;
- размер и положение окна;
- последняя открытая вкладка;
- пути карт, результатов, рабочих папок и словарей;
- галочки Restorer и Deprotector;
- история путей (до 10 значений на поле).

Файл создаётся автоматически. Пример структуры:
`wc3toolkit_config.example.json`.

Сохранить настройки вручную: кнопка **Сохранить** в шапке или `Ctrl+S`.
Настройки также сохраняются при закрытии окна. Запись атомарная: через
временный файл, замену и резервную копию `.bak`.

## Управление в GUI

- `Ctrl+1` / `Ctrl+2` — переключение вкладок;
- `Ctrl+S` — сохранить настройки;
- `Ctrl+A`, `Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Delete` — работа с полями;
- `×` рядом с полем — очистка;
- `▼` рядом с полем — история путей;
- карту `.w3x` / `.w3m` можно перетащить в окно.

## Структура проекта

```text
wc3restorer/
  gui.py                окно Restorer/Deprotector
  cli.py                команды CLI
  settings.py           конфиг и атомарная запись
  mpq.py, stormlib.py   работа с MPQ через StormLib
  crypto.py, pack.py    хеши, шифрование и упаковка карты
  listfile.py           восстановление имён файлов
  xdep.py               порт X-deprotect
  formats/              w3i, doo, imp, wts, w3e и объекты
  gamedata/             чтение SLK/TXT и метаданных объектов
  recover/              восстановление карты, объектов и способностей
  script/               разбор JASS, WTG/WCT и генерация скриптов
_vendor/                StormLib.dll, StormLib.h, History.txt, лицензия
tools/                  вспомогательные CLI-инструменты
  integrity.py          проверка SHA-256 по manifest.sha256
  make_manifest.py      генерация manifest.sha256
Wc3Toolkit.bat          запуск GUI
Установить.bat          установка, зависимости, проверка и ярлык
Создать_ярлык.bat       ярлык на рабочем столе
Проверка_целостности.bat  запуск проверки целостности
manifest.sha256         хеши файлов приложения
requirements.txt        зависимости Python
wc3toolkit_config.example.json  пример конфигурации GUI
```

## Ограничения и статус

- Исходная карта открывается только для чтения; результат всегда
  записывается в отдельный файл.
- Deprotector является поведенческим портом X-deprotect, а не
  декомпиляцией или реверс-инжинирингом `xDeprotector`.
- На проверочной карте Survival Island (4 756 297 байт) результат
  Deprotector совпал по `war3map.j`, `war3map.w3i`, `war3map.doo`,
  `war3mapUnits.doo`, `WTG`, `war3map.w3e`, `war3map.wpm`,
  `war3map.shd`, `war3map.mmp` и заголовку карты. `war3map.wct`
  совпал по смыслу, но не байт-в-байт: остались косметические отличия
  в отступах четырёх функций (`zJ4`, `main2`, `config`, `InitTrig_init`).
- `war3map.imp` проверялся на 591 запись: отсутствующих файлов не было;
  `jass_tool check --xdep` возвращает `ok`.
- Полный прогон Restorer требует папку SLK-данных игры; на проверочной
  машине она отсутствовала, поэтому Restorer через GUI не проверялся
  до конца.
- Карту после восстановления рекомендуется проверить в World Editor
  вручную.
- Сборка в один `.exe` через PyInstaller пока не входит в проект.
- Утилита не заменяет резервное копирование исходных карт.

## Лицензия

Код проекта распространяется по лицензии MIT — см. [`LICENSE`](LICENSE).
Для StormLib в `_vendor/` действует отдельная MIT-лицензия; уведомления
и ссылки собраны в [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

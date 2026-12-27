# ANT N7.7 · воспроизведение

[Протокол](../../research/n7/n77_brief/protocol.json) · [Регистрация](n77_registration.md) · [Отчёт](n77_results.md) · [Результаты и хеши](../../results/n7/n77)

Команды из корня ANT используют Python 3.12 или новее и стандартную библиотеку. Для подтверждения нужна [зафиксированная конфигурация](../../configs/n7/n77_registration.json) в текущем коммите. В опубликованной паре запусков Windows использовал CPython 3.12.14, Ubuntu — CPython 3.14.4. На Ubuntu замените `python` на `python3`, если нет команды `python`.

## Исходный архив

В распакованном приложении `ANT_N77_CODEX.zip` сохранены генератор 32 старых сетей, наблюдатель и сырые эталоны. SHA-256 ZIP записан в регистрации. `--repo` проверяет закреплённые в архиве исходники и повторяет старую серию.

```sh
python -B verify.py
python -B verify.py --repo /path/to/ANT --workers 6
```

## Пилот в проекте

```sh
python -B -m unittest discover -s tests -v
python -Bu -m ant.n77.experiment run artifacts/n77-dev-v2 --split dev --workers 6
python -B research/n7/n77_brief/observer.py artifacts/n77-dev-v2/raw artifacts/n77-dev-analysis-v2 --split dev
python -B -m tools.n77_audit artifacts/n77-dev-v2 artifacts/n77-dev-audit-v2.json --split dev
```

Аудит пилота сравнивает распакованные хеши четырёх основных эталонных журналов. Семь файлов в `artifacts/n77-dev-analysis-v2` можно побайтово сверить с `research/n7/n77_brief/dev`.

## Подтверждение

```sh
python -Bu -m ant.n77.experiment run artifacts/n77-confirm-v1 --split confirm --workers 6
python -B -m ant.n77.experiment verify artifacts/n77-confirm-v1 --split confirm
python -B research/n7/n77_brief/observer.py artifacts/n77-confirm-v1/raw artifacts/n77-confirm-analysis-v1 --split confirm
python -B -m tools.n77_restart_observer artifacts/n77-confirm-v1/raw artifacts/n77-confirm-analysis-v1/phase.csv artifacts/n77-confirm-analysis-v1/restart.csv
python -Bu -m tools.n77_audit artifacts/n77-confirm-v1 artifacts/n77-confirm-audit-v1.json --split confirm
```

Генератор атомарно закрывает отдельный файл каждой готовой сети. Для возобновления остановленного процесса без `complete.json` повторите команду `run` с тем же каталогом и `--resume`. Готовые журналы закрывает `complete.json` с размерами и хешами распакованных данных. Если генерация уже завершилась, продолжайте с `verify`. Каталоги повторного пересчёта и файлы повторного аудита должны быть новыми.

В `raw/actions.csv.gz` находятся все решения основных ветвей, а в `timeout.csv` — только хвосты после сигнала. Для полного ряда счётчика берётся исходный `cut_chosen` подходящего чтения, после сигнала соответствующий хвост заменяется. Отдельный `restart.csv` покрывает выбранные продолжения 8 + 128. `states.jsonl` содержит подписи границ. `snapshots.jsonl.gz` хранит восстанавливаемые клетки, позицию, температуру и состояние счётчика. `tapes.jsonl.gz` хранит входы и полную историю обучения с выдачами. Аудитор проверяет целостность каждого снимка и повторяет 64 закрытых решения H от конца `familiar` из загруженного состояния на каждой сети.

## Опубликованные таблицы и графики

Для графиков использован Matplotlib 3.10.8. Экспорт выполняется в новый каталог.

```sh
python -B -m tools.n77_publish artifacts/n77-confirm-v1/raw artifacts/n77-confirm-analysis-v1 artifacts/n77-confirm-export-v1
```

`phase.csv.gz` содержит данные каждой ветви на границах фаз, включая первые и последние 16 шагов. `networks.csv.gz` и `contrasts_by_network.csv.gz` дают оценки по сетям и исходные пары для всех 24 проверок. `timeouts.csv.gz` содержит все сети со счётчиком, пустой `alarm` означает отсутствие сигнала. `restart.csv.gz` содержит отобранные продолжения. `pairs.csv.gz` хранит сравнение witness и clash. `temperature.csv` и `inactivity.csv` дают исходные числа для двух SVG. [Манифест приёмки](../../results/n7/n77/verification.json) связывает результаты, сырые журналы и две платформы.

При выпуске описательный экспорт `diagnostics.json` уточнён. Итоги случайных проб подписаны как 128 шагов `probe`, а `main` содержит только 192-шаговые траектории. Остальные таблицы побайтово совпали при повторной сборке. Пробелы и окончания строк SVG нормализованы, координаты графиков совпали. Хеши версии экспорта до и после уточнения приведены в манифесте приёмки.

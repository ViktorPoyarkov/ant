# ANT N7.12 · воспроизведение

[Задание](../../research/n7/n712_brief/ANT_N712_RESEARCH_TASK.md) · [Протокол](../../research/n7/n712_brief/protocol.json) · [Регистрация](n712_registration.md) · [Отчёт](n712_results.md) · [Манифест проверки](../../results/n7/n712/verification.json)

На Windows и Ubuntu нужен CPython 3.12. Полный комплект распакован отдельно в `artifacts/n712-bundle`. Из этого каталога команда `python -B verify.py --replay --workers 4` проверяет файлы, запускает 23 архивных теста и сравнивает две пары распакованных журналов и 19 пересчитанных таблиц. Независимая реализация пилота на словарях сверяет 524 288 эпизодов `joint` и 8 192 состояния. Код независимого оценщика и его протокол также лежат в `research/n7/n712_brief`.

Из корня ANT можно сопоставить ретроспективу с исходными журналами опубликованной N7.11 и запустить проектные тесты.

```sh
python -B -m tools.n712_retro artifacts/n711-confirm-v1/raw results/n7/n711 artifacts/n712-bundle
python -B -m unittest discover -s tests -v
```

Для подтверждения нужен коммит с зафиксированным `configs/n7/n712_registration.json`. Команда проверяет на обеих системах идентичность версии кода и входов в регистрации.

```sh
python -Bu -m ant.n712.experiment run artifacts/n712-confirm-v1 --split confirm --workers 8
python -B -m ant.n712.experiment verify artifacts/n712-confirm-v1 --split confirm
python -B research/n7/n712_brief/score.py confirm artifacts/n712-confirm-v1/raw/blocks.csv.gz artifacts/n712-confirm-scores.csv
python -Bu -m tools.n712_audit artifacts/n712-confirm-v1 artifacts/n712-confirm-audit-v1.json artifacts/n712-confirm-last-v1.csv --split confirm --workers 8
python -B -m tools.n712_publish artifacts/n712-confirm-v1/raw/blocks.csv.gz artifacts/n712-confirm-scores.csv artifacts/n712-confirm-last-v1.csv artifacts/n712-confirm-analysis-v1 --split confirm
python -B -m tools.n712_chart artifacts/n712-confirm-analysis-v1/recovery.csv artifacts/n712-confirm-analysis-v1/recovery.svg
```

Для рабочего пилота замените `confirm` на `dev` в аргументах и путях, а в аудите добавьте `--archive artifacts/n712-bundle`. Оценки пилота воспроизводят `research/n7/n712_brief/results/proposed_dev.csv`. На Ubuntu используется CPython из `artifacts/n78-runtime/python/bin/python3.12`.

В папке результатов прогона `raw` содержит полные входы и обе последовательности решений, блоки по 64 эпизода, журнал комиссий и физических исходов `settlement.csv.gz`, а также `snapshots.jsonl.gz`. В снимке хранятся 16 буферов по 124 байта, следующий эпизод, ссылка на ленту и цена. Для контрольной ветви `yoked` расписание первых решений берётся из той же записи `joint`. Значение неизменяемой части H сохранено в `base-cell.bin`. Записи выплат представлены в восьмых долях, а столбец физического выигрыша в журнале сдвинут на 8 перед кодированием в hex. `decisions.csv.gz` хранит сумму возврата со сдвигом 18, исходный формат архива.

Каждая сеть сохраняется атомарно в отдельный файл с контрольной суммой. При наличии `manifest.json` и отсутствии `complete.json` дождитесь выхода прежнего процесса и повторите `run` с `--resume` для того же каталога. При наличии `complete.json` начните с `verify`. Для повторной оценки, аудита и экспорта укажите новые выходные файлы.

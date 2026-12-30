# N7.16 · воспроизведение

SHA-256 исходного `ANT_N716_CODEX.zip` равен `6db026f2e31f8bc98f4d685d935bb221f50bab7a438b2e552331c3a9b373293c`. Из корня распакованного комплекта запустите `python -Bu verify.py --replay --workers 4`. Результат включает 24 теста и сверку семи файлов. Среда подтверждения использует CPython 3.12, NumPy 2.3.5, C++17 и `OPENBLAS_NUM_THREADS=1`.

Модуль `ant/n716` использует то же ядро и тот же генератор исходных сообщений, что и N7.15. Их пять исходных файлов совпадают с приложением. Генератор проверяет три опорных режима на общих совместимых лентах. Независимый Python использует предыдущий проектный обучающий модуль и заново вычисляет оба хода, прогноз, оплату, решение о пробе и полный сериализованный снимок.

```bash
export OPENBLAS_NUM_THREADS=1
python -B -m unittest -q ant.n716.test_n716
python -Bu -m ant.n716.run generate dev artifacts/n716-dev-v1 --workers 6
python -Bu -m ant.n716.run score dev artifacts/n716-dev-v1 artifacts/n716-dev-results-v1
python -B -m tools.n716_validate pilot artifacts/n716-bundle artifacts/n716-dev-v1 artifacts/n716-dev-results-v1
python -Bu -m tools.n716_validate independent dev artifacts/n716-dev-v1 artifacts/n716-session/n716-independent-dev.json --workers 6
```

Запуск `confirm` сверяет фактические хеши источников, состав выборки и регистрацию в истории Git. При прерывании генерации повторите ту же команду после остановки старого процесса. Совпавшие по манифесту контрольные точки каждой законченной сети сохраняются. Для повторной оценки передайте новый выходной каталог и копию исходных таблиц с их манифестом.

```bash
python -Bu -m ant.n716.run generate confirm artifacts/n716-confirm-v1 --workers 6
python -Bu -m ant.n716.run score confirm artifacts/n716-confirm-v1 artifacts/n716-confirm-results-v1
python -Bu -m tools.n716_validate independent confirm artifacts/n716-confirm-v1 artifacts/n716-session/n716-independent-confirm.json --workers 6
```

На Windows C++ запускается в WSL. Полная независимая сверка выбранных траекторий и оценщик запускаются также нативным Python Windows. В Windows и на сервере сырые таблицы и контрольные точки находятся в `ANT/artifacts/n716-confirm-v1`. В `paths.csv.gz` содержатся команды и SHA-256 лент, полных журналов и последовательностей снимков. `windows.csv` хранит целочисленные суммы по окнам, `frozen.csv` — траектории без обновления памяти. На сетях DEV нативная сверка проверяет всю матрицу для первого номера и три практических режима в двух тарифных средах для остальных. В подтверждении те же тарифные траектории проверяются на первых и последних четырёх зарегистрированных номерах.

[Задание](../../research/n7/n716_brief/ANT_N716_RESEARCH_TASK.md) · [Протокол комплекта](../../ant/n716/protocol.json)

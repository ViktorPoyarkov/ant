# ANT N7.14 · воспроизведение

[Задание](../../research/n7/n714_brief/ANT_N714_RESEARCH_TASK.md) · [Протокол](../../research/n7/n714_brief/protocol.json) · [Регистрация](n714_registration.md) · [Отчёт](n714_results.md) · [Манифест проверки](../../results/n7/n714/verification.json)

Полный распакованный архив лежит в `artifacts/n714-bundle`. `python -B verify.py --replay --workers 4` из этой папки проверяет 50 файлов по SHA-256, запускает 23 теста и пересчитывает 24 файла. Требуются CPython 3.12, NumPy 2.3.5 и C++17. Полный архивный повтор проведён на сервере Ubuntu и в WSL на машине Windows. Отдельная команда `python -B artifacts/n714-bundle/independent.py artifacts/n714-bundle/data artifacts/n714-native-independent.csv --workers 5` из корня ANT проверяет пилот в нативном Python Windows без C++.

Для полной рабочей серии используйте `--split confirm` после получения коммита регистрации. На сервере активируйте частную папку NumPy и компилятора через `PYTHONPATH` и `PATH`. В Windows добавьте `--wsl-engine artifacts/n714-runtime/engine-wsl.so` к команде `run`. Эта библиотека построена из предоставленного `engine.cpp` командой `g++ -O3 -std=c++17 -shared -fPIC engine.cpp -o engine-wsl.so` в дистрибутиве Ubuntu под WSL.

```sh
python -Bu -m ant.n714.experiment run artifacts/n714-confirm-v1 --split confirm --workers 8
python -B -m ant.n714.experiment verify artifacts/n714-confirm-v1 --split confirm
python -B -m tools.n714_publish score artifacts/n714-confirm-v1 artifacts/n714-confirm-scores.csv --split confirm
python -Bu -m tools.n714_audit artifacts/n714-confirm-v1 artifacts/n714-confirm-audit-v1.json --split confirm --workers 8
python -B -m tools.n714_publish export artifacts/n714-confirm-v1 artifacts/n714-confirm-scores.csv artifacts/n714-confirm-analysis-v1 --split confirm
python -Bu -m tools.n714_independent artifacts/n714-confirm-v1/data/trace.csv.gz artifacts/n714-confirm-native-independent.json --split confirm --workers 8
```

Исходный оценщик для полного набора вмешательств также доступен как `python -B research/n7/n714_brief/score.py confirm artifacts/n714-confirm-v1/data artifacts/n714-confirm-v1/results path/to/new-criteria.csv`. Для пилота замените `confirm` на `dev`, в аудите передайте `--archive artifacts/n714-bundle`. Историческая сверка выполняется командой `python -B -m tools.n714_retro artifacts/n713-confirm-v1/raw results/n7/n713 artifacts/n714-bundle artifacts/n714-retro-by-network.csv`. Тесты проекта — `python -B -m unittest discover -s tests -v`.

Прерванный запуск с `manifest.json` и без `complete.json` продолжайте той же командой с `--resume` после выхода прежнего процесса. Папка `journals` содержит gzip-записи по сетям, в `checkpoints` находятся подписанные метрики и хеши распакованных записей. В каждом мире фиксируются 57 байт входа на эпизод, 28 байт журнала основного формата или четыре байта исходного, 32 образа по 1 984 байта на траекторию и отметка вмешательства. Пары вмешательств записываются отдельно. Образ H лежит в `base-cell.bin`. Скрипт аудита повторно читает полные ленты, выплаты, маршруты и снимки, заново формирует семь таблиц оценщика. При уже записанном `complete.json` запускайте `verify`. Для повторной оценки используйте новые выходные пути.

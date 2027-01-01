# N7.18 · воспроизведение

SHA-256 архива `ANT_N718_CODEX.zip` равен `6e7767124b65465ff275cbbe51c50c5e163732420274c92f33eee4e5ea1b1646`. В корне распакованного комплекта выполните следующие команды с CPython 3.12, NumPy 2.3.5 и C++17.

```bash
export OPENBLAS_NUM_THREADS=1
python -B -m unittest -v test_n718.py
python -B verify.py --workers 7
```

Повтор включает аудит 256 опубликованных сетей N7.17, все 32 сети DEV и 640 независимых повторов на Python. Проектный код использует ядро N7.17 и его прежние зависимости N7.15. Проверка источников учитывает изменения путей подключения. Аудит проекта сравнивает подписи и выбор срока по 3 072 траекториям подтверждения N7.17, а также восемь полей в 2 304 строках калибровки.

```bash
python -B -m tools.n718_validate audit artifacts/n718-bundle artifacts/n717-confirm-v1 artifacts/n718-session/audit-crosscheck.json
python -B -m unittest -q ant.n718.test_n718
python -Bu -m ant.n718.run generate dev artifacts/n718-dev-v1 --workers 7
python -Bu -m ant.n718.run score dev artifacts/n718-dev-v1 artifacts/n718-dev-results-v1
python -B -m tools.n718_validate pilot artifacts/n718-bundle artifacts/n718-dev-v1 artifacts/n718-dev-results-v1
python -Bu -m ant.n718.independent artifacts/n718-dev-v1 --workers 7
```

Если комплект распакован в другую папку, передайте её тестам через `ANT_N718_TEST_BUNDLE`.

## Подтверждение

Генератор сверяет регистрацию в коммите, исходники и диапазон. Каждая завершённая сеть сохраняется в отдельной контрольной точке. Для возобновления используйте прежний каталог после завершения предыдущего процесса.

```bash
export OPENBLAS_NUM_THREADS=1
python -Bu -m ant.n718.run generate confirm artifacts/n718-confirm-v1 --workers 8
python -Bu -m ant.n718.run score confirm artifacts/n718-confirm-v1 artifacts/n718-confirm-results-v1
python -Bu -m ant.n718.independent artifacts/n718-confirm-v1 --confirm --workers 8
```

Для повторной оценки скопируйте `rows.csv`, `traces.csv.gz`, `run.json` и `complete.json` в отдельный входной каталог. Затем запустите ту же команду оценки с новым выходным каталогом. На Windows C++ работает через WSL. Независимый Python и оценщик также запускаются нативно в Windows.

На обеих площадках `artifacts/n718-confirm-v1` содержит сырые таблицы, хеши распакованных данных, версии среды и контрольные точки. В `traces.csv.gz` записаны битовые последовательности движений и покупок, а также подписи лент, журналов, снимков и контроллера. Полные журналы этапов и короткие статусы находятся в `artifacts/n718-session`. [Задание](../../research/n7/n718_brief/ANT_N718_RESEARCH_TASK.md) · [Протокол](../../ant/n718/protocol.json)

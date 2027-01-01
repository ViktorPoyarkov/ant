# N7.19 · воспроизведение

SHA-256 архива `ANT_N719_CODEX.zip` равен `92bd598fbdbf9383b6ec2d4f339b578247005d9bf395db649ce4cf5b03b76e66`. В корне распакованного комплекта выполните следующие команды с CPython 3.12, NumPy 2.3.5 и компилятором C++17.

```bash
export OPENBLAS_NUM_THREADS=1
python -B -m unittest -v test_n719.py
python -B verify.py --workers 7
```

Архивный повтор включает аудит 256 опубликованных сетей N7.18 и пилот на 32 сетях DEV. Модуль `ant/n719` подключает проектное ядро N7.18 и использует имеющиеся генератор и калибровку. Пути подключений и пути к фикстурам изменены при переносе. Оригиналы источников из `prev` сверяются с контрольными суммами комплекта N7.18.

```bash
python -B -m tools.n719_validate audit artifacts/n719-bundle artifacts/n718-confirm-v1 artifacts/n719-session/audit-crosscheck.json
python -B -m unittest -q ant.n719.test_n719
python -Bu -m ant.n719.run generate dev artifacts/n719-dev-v1 --workers 8
python -Bu -m ant.n719.run score dev artifacts/n719-dev-v1 artifacts/n719-dev-results-v1
python -B -m tools.n719_validate pilot artifacts/n719-bundle artifacts/n719-dev-v1 artifacts/n719-dev-results-v1
python -Bu -m ant.n719.python_check artifacts/n719-dev-v1 --workers 8
```

При другой распаковке укажите её путь в `ANT_N719_TEST_BUNDLE`. В первые 512 эпизодов на каждой ленте выполняется общая калибровка N7.18. Затем правила применяются к 1 536 эпизодам после перезапуска. Полная стоимость включает калибровку и оплату последних показаний. При сравнении расписаний равенство бюджета проверяется по сохранённым покупкам.

## Подтверждение

Генератор сверяет регистрацию с состоянием исходников и диапазона. Для возобновления дождитесь остановки предыдущего процесса и используйте прежний каталог. Каждая готовая сеть имеет контрольную точку.

```bash
export OPENBLAS_NUM_THREADS=1
python -Bu -m ant.n719.run generate confirm artifacts/n719-confirm-v1 --workers 8
python -Bu -m ant.n719.run score confirm artifacts/n719-confirm-v1 artifacts/n719-confirm-results-v1
python -Bu -m ant.n719.python_check artifacts/n719-confirm-v1 --confirm --workers 8
```

Для повторной оценки скопируйте `windows.csv.gz`, `traces.csv.gz`, `run.json` и `complete.json` в новый входной каталог и укажите новый выходной каталог. Windows использует WSL для C++ и нативный Python для оценки и независимого повтора. В `artifacts/n719-confirm-v1` на обеих площадках сохранены полные таблицы, контрольные точки и манифесты. Трассы содержат битовые последовательности и подписи лент, калибровки, журнальных записей и снимков. Полные логи находятся в `artifacts/n719-session`. [Протокол](../../ant/n719/protocol.json) · [Исходное задание](../../research/n7/n719_brief/ANT_N719_RESEARCH_TASK.md)

# N7.17 · воспроизведение

SHA-256 архива `ANT_N717_CODEX.zip` равен `de71d4bfd2078ca40876cb5411f4a55f30a0d392e090e0591efd6486abae7744`. Из корня распакованного комплекта запустите `python -B verify.py` и `python -B verify.py --replay --workers 5`. Требуются CPython 3.12, NumPy 2.3.5 и C++17. На Windows полные прогоны ядра выполняются в WSL.

Четыре файла старого ядра из архива совпадают с файлами `ant/n715`. Модуль `ant/n717` использует это ядро и собственную обёртку очереди. Движение выполняется до предложения о покупке. Плата записывается после выбора, а символ, номер выбора, контекст и плата сохраняются до наступления срока 1, 4 или 16. Один снимок 16 клеток содержит 2 240 байт. Снимок проверяется восстановлением каждые 64 эпизода.

## Пилот

```bash
export OPENBLAS_NUM_THREADS=1
python -B -m unittest -q ant.n717.test_n717
python -Bu -m ant.n717.run generate dev artifacts/n717-dev-v1 --workers 7
python -Bu -m ant.n717.run score dev artifacts/n717-dev-v1 artifacts/n717-dev-results-v1
python -B -m tools.n717_validate pilot artifacts/n717-bundle artifacts/n717-dev-v1 artifacts/n717-dev-results-v1
python -Bu -m tools.n717_validate independent dev artifacts/n717-dev-v1 artifacts/n717-session/native-dev.json --workers 7
```

На DEV независимый Python сверяет десять архивных сочетаний мира и режима и шесть сочетаний калибровки `find`, `open` и `matched` в `gap4` и `gap16` на каждом из 32 номеров. На подтверждении тот же набор повторяется на первых и последних четырёх номерах. Сравниваются подписи полного журнала, входной ленты и всех снимков, а также битовые последовательности движений и покупок.

## Подтверждение

Генератор сверяет хеши исходников и номера с регистрацией из коммита. Одна завершённая сеть записывается в отдельную контрольную точку. После завершения старого процесса ту же команду можно повторить с тем же каталогом. Для оценки копии сохраните три распаковываемые таблицы и файлы `run.json` и `complete.json`. Результат повторной оценки пишите в отдельный каталог.

```bash
export OPENBLAS_NUM_THREADS=1
python -Bu -m ant.n717.run generate confirm artifacts/n717-confirm-v1 --workers 8
python -Bu -m ant.n717.run score confirm artifacts/n717-confirm-v1 artifacts/n717-confirm-results-v1
python -Bu -m tools.n717_validate independent confirm artifacts/n717-confirm-v1 artifacts/n717-session/native-confirm.json --workers 8
```

В `artifacts/n717-confirm-v1` на каждой площадке находятся `windows.csv`, `delay.csv`, `paths.csv.gz`, контрольные точки и манифесты. Журнал содержит последовательности решений и подписи полных записей и снимков. В `artifacts/n717-session` находятся полные журналы запуска. Файлы `SHA256SUMS` относятся к хранимому представлению. Для межплатформенной сверки служат хеши распакованных таблиц из `complete.json`.

[Задание](../../research/n7/n717_brief/ANT_N717_RESEARCH_TASK.md) · [Протокол](../../ant/n717/protocol.json)

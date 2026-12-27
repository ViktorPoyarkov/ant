# ANT N7.8 · воспроизведение

[Задание](../../research/n7/n78_brief/ANT_N78_RESEARCH_TASK.md) · [Протокол](../../research/n7/n78_brief/design.json) · [Регистрация](../../configs/n7/n78_registration.json) · [Отчёт](n78_results.md) · [Проверка обеих платформ](../../results/n7/n78/verification.json)

Используется CPython 3.12 со стандартной библиотекой. Эталонные журналы и исходный рисунок хранятся в приложении `ANT_N78_CODEX.zip`. Для полного воспроизведения комплекта запустите из распакованного архива.

```sh
python -B verify.py --replay --workers 6
```

Следующие команды выполняются из корня репозитория. `dev` использует 32 прежние сети. `confirm` открывает новые идентификаторы только при совпадении кода и дизайна с регистрацией в текущем коммите.

```sh
python -B -m unittest discover -s tests -v
python -Bu -m ant.n78.experiment run artifacts/n78-confirm-v1 --split confirm --workers 6
python -B -m ant.n78.experiment verify artifacts/n78-confirm-v1 --split confirm
python -B research/n7/n78_brief/observer.py artifacts/n78-confirm-v1/raw artifacts/n78-confirm-analysis-v1 --split confirm
python -Bu -m tools.n78_audit artifacts/n78-confirm-v1 artifacts/n78-confirm-audit-v1.json artifacts/n78-confirm-transfer-v1.csv --split confirm
```

Для возобновления проверьте, что прежний процесс завершился. Если `complete.json` отсутствует, повторите `run` с `--resume` и тем же каталогом. Индивидуальные контрольные точки закрываются атомарно. При наличии `complete.json` начните с `verify`. Независимый наблюдатель и аудит записывают вывод в новые файлы.

Для рабочего пилота используйте те же команды с `--split dev` и именами `n78-dev-*`. Добавьте `--archived artifacts/n78-bundle` к аудиту пилота для сравнения распакованных хешей с архивом. Семь CSV и `counts.json` от наблюдателя сверяются с `research/n7/n78_brief/dev/choice`.

В `raw/choice` хранятся журналы T и F и отпечатки этапов T. `bridge.csv.gz` содержит перенос P. В `snapshots.jsonl.gz` хранятся исходная память, байты ожидания, часы, RNG выдач, температура, положение, последнее действие, сигнал и отложенное измерение P. `tapes.jsonl.gz` содержит внешние входы и историю обучения. Аудитор пересчитывает все решения из загруженных состояний на границах фаз. Наблюдатель независимо ведёт историю ожидания списками и применяет закреплённые 16 сравнений.

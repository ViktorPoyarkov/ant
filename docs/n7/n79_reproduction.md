# ANT N7.9 · воспроизведение

[Исходное задание](../../research/n7/n79_brief/ANT_N79_RESEARCH_TASK.md) · [Протокол](../../research/n7/n79_brief/protocol.json) · [Регистрация](n79_registration.md) · [Отчёт](n79_results.md) · [Манифест проверки](../../results/n7/n79/verification.json)

Нужен CPython 3.12. В опубликованных запусках Windows использует 3.12.14, Ubuntu — 3.12.16. Исходные журналы эталона хранятся в приложении `ANT_N79_CODEX.zip`. Из распакованного комплекта запустите `python -B verify.py --replay --workers 6`.

Из корня ANT можно сверить все общие поля ретроспективы с полным журналом подтверждения N7.8.

```sh
python -B -m tools.n79_retro artifacts/n78-confirm-v1/raw/bridge.csv.gz artifacts/n79-bundle/raw/audit78.csv.gz
python -B -m unittest discover -s tests -v
```

Следующая последовательность проводит подтверждение по регистрации в текущем коммите.

```sh
python -Bu -m ant.n79.experiment run artifacts/n79-confirm-v1 --split confirm --workers 8
python -B -m ant.n79.experiment verify artifacts/n79-confirm-v1 --split confirm
python -B research/n7/n79_brief/score.py artifacts/n79-confirm-v1/raw artifacts/n79-confirm-analysis-v1 --split confirm
python -Bu -m tools.n79_audit artifacts/n79-confirm-v1 artifacts/n79-confirm-audit-v1.json --split confirm --workers 8
```

Для пилота используйте `--split dev`, имена `n79-dev-*` и перед вызовом `score.py` скопируйте `artifacts/n79-bundle/raw/audit78.csv.gz` в рабочий `raw`. Добавьте `--archive artifacts/n79-bundle` к команде аудита пилота для побайтовой сверки четырёх журналов. Восьмёрку файлов наблюдателя можно сверить с `research/n7/n79_brief/dev`.

При остановке проверьте, что прежний процесс завершился. Если `complete.json` ещё нет, добавьте `--resume` к первоначальной команде `run`, сохранив каталог. Программа проверяет подпись каждого сохранённого пакета и вычисляет недостающие сети. После появления `complete.json` начинайте с `verify` и используйте новые пути для повторного анализа.

В подтверждении на Windows прервался пересчёт после сохранения сырых журналов. Возобновление началось с этих журналов, итоговые папки наблюдателя и аудита получили окончание `v2`. Манифест проверяет равенство с итогами Ubuntu.

Снимки содержат обе памяти клетки, отложенные данные, RNG, часы, позицию, температуру и таймер. Для восстановления буферы сохраняют исходную ёмкость, включая лимит 8 192 байта. Проверяющий заново читает H и W и воспроизводит сегменты из восстановленных границ. Независимый наблюдатель пересчитывает W списками и не использует упакованное представление клетки.

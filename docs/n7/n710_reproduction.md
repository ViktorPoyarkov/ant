# ANT N7.10 · воспроизведение

[Задание](../../research/n7/n710_brief/ANT_N710_RESEARCH_TASK.md) · [Протокол](../../research/n7/n710_brief/protocol.json) · [Регистрация](n710_registration.md) · [Отчёт](n710_results.md) · [Манифест проверки](../../results/n7/n710/verification.json)

Нужен CPython 3.12. Эталон хранится в исходном `ANT_N710_CODEX.zip`. Из приложенного распакованного комплекта запустите `python -B verify.py --replay --workers 8`. Команда запускает 18 тестов, воспроизводит шесть журналов и пересчитывает 15 таблиц. Все шесть журналов сравниваются после распаковки.

Из корня ANT можно сопоставить ретроспективу с опубликованной серией N7.9 по всем общим полям.

```sh
python -B -m tools.n710_retro artifacts/n79-confirm-v1/raw/steps.csv.gz artifacts/n710-bundle/raw/history.csv.gz
python -B -m unittest discover -s tests -v
```

Подтверждение выполняется из корня репозитория. Регистрация должна быть доступна из текущего коммита, а зафиксированные код и входы должны совпадать.

```sh
python -Bu -m ant.n710.experiment run artifacts/n710-confirm-v1 --split confirm --workers 8
python -B -m ant.n710.experiment verify artifacts/n710-confirm-v1 --split confirm
python -B research/n7/n710_brief/score.py artifacts/n710-confirm-v1/raw artifacts/n710-confirm-analysis-v1 --split confirm
python -Bu -m tools.n710_audit artifacts/n710-confirm-v1 artifacts/n710-confirm-audit-v1.json --split confirm --workers 8
```

Для пилота используйте `--split dev` и каталоги `n710-dev-*`. Скопируйте архивные `history.csv.gz` и `sides.csv.gz` из `artifacts/n710-bundle/raw` в рабочий `raw` до команды `score.py`. Добавьте `--archive artifacts/n710-bundle` к аудиту пилота. Независимые таблицы пилота можно сверить с `research/n7/n710_brief/dev`.

Для возобновления дождитесь завершения прежнего процесса. При наличии `manifest.json` и отсутствии `complete.json` повторите `run` в тот же каталог с `--resume`. Готовые сети остаются в индивидуальных контрольных точках. При наличии `complete.json` начните с `verify`. Для повторного наблюдателя и аудита используйте новые выходные пути. На Ubuntu используется переносимый `artifacts/n78-runtime/python/bin/python3.12`.

В полном снимке хранятся исходная память H, буфер ожидания и команды, отложенная запись, часы, температура и состояние генератора. По каждому идентификатору журнал лент хранит входы комнат, источник расписаний blind и shuffle, ленты тепловой среды, общий знак scramble и историю обучения. Аудит загружает точки восстановления, заново вычисляет H и W и сверяет продолжения, включая замороженные запросы.

# ANT N7.11 · воспроизведение

[Задание](../../research/n7/n711_brief/ANT_N711_RESEARCH_TASK.md) · [Протокол](../../research/n7/n711_brief/protocol.json) · [Регистрация](n711_registration.md) · [Отчёт](n711_results.md) · [Манифест проверки](../../results/n7/n711/verification.json)

Нужен CPython 3.12. Для исходной серии распакуйте `ANT_N711_CODEX.zip` в `artifacts/n711-bundle` и выполните из этого каталога `python -B verify.py --replay --workers 8`. Команда сверяет манифест, запускает 20 тестов и второй контроллер на 196 608 шагах, затем заново собирает и сравнивает пять исходных журналов и десять таблиц.

Из корня ANT можно сверить ретроспективу с исходными данными подтверждения N7.10 и запустить тесты проекта.

```sh
python -B -m tools.n711_retro artifacts/n710-confirm-v1/raw artifacts/n711-bundle/data/reference.csv
python -B -m unittest discover -s tests -v
```

Команды подтверждения выполняются из корня ANT на ревизии с регистрацией и неизменными зафиксированными входами. Полные журналы сохраняются в `artifacts/n711-confirm-v1` на обеих системах.

```sh
python -Bu -m ant.n711.experiment run artifacts/n711-confirm-v1 --split confirm --workers 8
python -B -m ant.n711.experiment verify artifacts/n711-confirm-v1 --split confirm
python -B research/n7/n711_brief/score.py confirm artifacts/n711-confirm-v1/raw/meters.csv artifacts/n711-confirm-v1/raw/additional.csv artifacts/n711-confirm-scores.csv
python -B -m tools.n711_publish artifacts/n711-confirm-v1/raw artifacts/n711-confirm-scores.csv artifacts/n711-confirm-analysis-v1 --split confirm
python -Bu -m tools.n711_audit artifacts/n711-confirm-v1 artifacts/n711-confirm-audit-v1.json --split confirm --workers 8
```

Для пилота замените `confirm` на `dev` в режимах и путях и передайте `--archive artifacts/n711-bundle` аудиту. Таблица `artifacts/n711-dev-scores.csv` сверяется с `research/n7/n711_brief/results/dev_checks.csv`. Для сверки остановок архив хранит итоговые оценки портов с десятью знаками после запятой. Аудит применяет тот же формат к проектным оценкам при сравнении, а в рабочем журнале сохраняет полную точность.

Запуск сохраняет каждую сеть целиком, с отдельной контрольной суммой. При наличии `manifest.json` и отсутствии `complete.json` дождитесь выхода прежнего процесса и повторите `run` в тот же каталог с `--resume`. При наличии `complete.json` начните с `verify`. Для повторного аудита и экспорта задайте новые пути вывода. На Ubuntu использован CPython из `artifacts/n78-runtime/python/bin/python3.12`.

Файл `base-cell.bin` хранит общий неизменяемый образ H. Снимок каждые 32 шага содержит 16 буферов по 124 байта, следующий шаг, цену и подпись входной ленты. Ключом ленты служат номер сети и мир. Журнал лент сохраняет подпись детерминированных входов и расписания контрольных ветвей. Аудит загружает каждый образ в свежие клетки и сверяет следующий блок. Для `pay` и `pay_yoked` выбор порта, команда и физический результат дополнительно сверяются с реализацией на списках.

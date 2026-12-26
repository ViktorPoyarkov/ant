# ANT N7.5 и N7.6 · воспроизведение

[Протокол N7.5](../../research/n7/n75_brief/ANT_N75_RESEARCH_TASK.md) · [Протокол N7.6](../../research/n7/n76_brief/ANT_N76_RESEARCH_TASK.md) · [Фиксация N7.5](n75_registration.md) · [Фиксация N7.6](n76_registration.md)

## Восстановление N7.5 и проверка пилотов

Распакуйте ANT_N75_RECOVERY.zip и ANT_N76_CODEX.zip в разные папки. В папке восстановления выполните `python -B restore.py /path/to/unpacked_N76 --out /path/to/output`. В этой сессии получен оригинальный архив N7.5 с SHA‑256 `c042d964df3af9946ecdbdbb06b135f5786b7a05e652ebecf0517dd789916697` на Windows и Ubuntu. Остальные файлы включают исходные десять чтений N7.5 и семнадцать чтений N7.6. По соответствующим инструкциям распакованных комплектов запускается `python -B verify.py --repo /path/to/ant --workers 6`. Генераторы из комплектов обслуживают прежние 32 сети.

В рабочей копии поставленные наблюдатели и протоколы лежат в `research/n7/n75_brief` и `research/n7/n76_brief`. Точные оригинальные ZIP и полные комплекты с сырыми входами сохранены отдельно в Downloads и в каталогах расчётов. Папки `artifacts/n75-restored-bundle` и `artifacts/n76-bundle` содержат всё для запуска исходных `verify.py`. Малый архив диагностики N7.5 и его таблицы сохранены в `research/n7/n75_brief/rare_audit`.

## Прогон проекта

Команды из корня ANT. В генераторе и аудите использован CPython 3.14.4 на Windows x86‑64 и Ubuntu x86‑64. Для архивных наблюдателей на Windows выполните команды `score.py` и `observer.py` стандартным CPython 3.12.14. В стандартном Ubuntu CPython 3.14.4 все команды используют один интерпретатор.

```sh
python -B -m unittest discover -s tests -v

python -Bu -m ant.n75.experiment run artifacts/n75-confirm-v1 --split confirm --workers 6
python -B -m ant.n75.experiment verify artifacts/n75-confirm-v1 --split confirm
python -B research/n7/n75_brief/score.py artifacts/n75-confirm-v1/raw.csv.gz artifacts/n75-confirm-analysis-v1 --split confirm
python -B -m tools.n7_sealed_audit n75 artifacts/n75-confirm-v1 artifacts/n75-confirm-audit-v1.json --split confirm
python -B -m tools.n7_read_resources n75 artifacts/n75-resources-v1.json

python -Bu -m ant.n76.experiment run artifacts/n76-confirm-v1 --split confirm --workers 6
python -B -m ant.n76.experiment verify artifacts/n76-confirm-v1 --split confirm
python -B research/n7/n76_brief/observer.py artifacts/n76-confirm-v1 artifacts/n76-confirm-analysis-v1 --split confirm
python -B -m tools.n7_sealed_audit n76 artifacts/n76-confirm-v1 artifacts/n76-confirm-audit-v1.json --split confirm
python -B -m tools.n7_read_resources n76 artifacts/n76-resources-v1.json
```

На разработке используется `--split dev` с другими каталогами и именами выходов. Для нового прогона выберите свободные имена. Для продолжения незавершённого прогона после остановки предыдущего процесса используйте тот же путь и `--resume`. Перед публикацией конечных таблиц каждая готовая сеть читается из подписанной контрольной точки. При наличии `complete.json` можно начать сразу с проверки, скорера или аудита. Подтверждающий запуск сверяет зарегистрированный в Git протокол, диапазон и хеши исходников.

Для сверки платформ используйте `python -B -m tools.n7_platform_match windows-audit.json linux-audit.json comparison.json`. Парные количества сетей воспроизводятся командой `python -B -m tools.n7_trial_report n76 artifacts/n76-confirm-analysis-v1 report.json`. График строится из тех же таблиц в Matplotlib 3.10.8 командой `python -B -m tools.n7_charts n76 artifacts/n76-confirm-analysis-v1 figures`. Для N7.5 замените обозначение этапа и путь к таблицам.

## Сырые данные и состояния

Полные каталоги находятся в локальном `ANT/artifacts/` и на сервере в `~/research/ANT/artifacts/`. В N7.5 это `n75-dev-v1` и `n75-confirm-v1`. В N7.6 это `n76-dev-v1` и `n76-confirm-v1`. В `complete.json` указаны SHA-256 распакованных таблиц и число строк. Метаданные регистрируют версии, исходный Git-коммит и номера сетей. В N7.5 `raw.csv.gz` содержит исторические задачи и прогнозы, `stress.csv.gz` дополнительные снимки общего и раздельного алфавитов. В N7.6 `legacy.csv.gz`, `fork.csv.gz` и `triplets.csv.gz` соответствуют контракту независимого наблюдателя.

Файлы `snapshots.jsonl.gz` и `tapes.jsonl.gz` содержат разницы байтов состояния, историю до точки, состояния генераторов продления и квоты. `tools.n7_sealed_audit` восстанавливает ячейки и проверяет подпись каждой пробы по запечатанной истории и её кадру. Код сравнивает состояния, ленты и локальные предсказания ветвей до получения разных измерений. В N7.6 сравниваются также слепые ветви, где метка мира может менять полную подпись истории у наблюдателя.

Результаты в Git содержат итоговые оценки, кривые, локальные разборы, манифесты и подписи сравниваемых машин. Большие сырые таблицы, снимки и контрольные точки хранятся в полных каталогах расчётов на обеих машинах.

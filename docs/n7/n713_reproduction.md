# ANT N7.13 · воспроизведение

[Задание](../../research/n7/n713_brief/ANT_N713_RESEARCH_TASK.md) · [Протокол](../../research/n7/n713_brief/protocol.json) · [Регистрация](n713_registration.md) · [Отчёт](n713_results.md) · [Манифест проверки](../../results/n7/n713/verification.json)

Для прогона нужен CPython 3.12. Распакованный полный комплект лежит в `artifacts/n713-bundle`. Из этой папки `python -B verify.py --replay --workers 4` проверяет манифест, 26 тестов, исторические `audit`, `fork`, `locate`, `trigger`, рабочие таблицы и их оценки, два распакованных журнала и независимый контроллер. `python -B verify.py --screen` дополнительно воспроизводит пять предварительных серий на прежних данных через GNU g++ и C++17. Исходник оценщика и его зависимости доступны в `research/n7/n713_brief`.

Из корня ANT можно сравнить историческое воспроизведение с исходными журналами `joint` N7.12 и запустить проектные тесты.

```sh
python -B -m tools.n713_retro artifacts/n712-confirm-v1/raw artifacts/n713-bundle artifacts/n713-retro-by-network.csv --workers 6
python -B -m unittest discover -s tests -v
```

Подтверждение требует зарегистрированного кода и входов. Команды из корня ANT одинаковы для Windows и Ubuntu.

```sh
python -Bu -m ant.n713.experiment run artifacts/n713-confirm-v1 --split confirm --workers 8
python -B -m ant.n713.experiment verify artifacts/n713-confirm-v1 --split confirm
python -B -m tools.n713_publish score artifacts/n713-confirm-v1/raw artifacts/n713-confirm-scores.csv --split confirm
python -Bu -m tools.n713_audit artifacts/n713-confirm-v1 artifacts/n713-confirm-audit-v1.json --split confirm --workers 8
python -B -m tools.n713_publish export artifacts/n713-confirm-v1/raw artifacts/n713-confirm-scores.csv artifacts/n713-confirm-analysis-v1 --split confirm
python -B -m tools.n713_chart artifacts/n713-confirm-analysis-v1/challenge_summary.csv artifacts/n713-confirm-analysis-v1/challenge.svg
```

При полном наборе пар `score` вызывает поставленный оценщик. Эквивалентная прямая команда — `python -B research/n7/n713_brief/score.py confirm artifacts/n713-confirm-v1/raw artifacts/n713-confirm-v1/raw/challenge.csv artifacts/n713-confirm-scores.csv`. Если до эпизода 1 760 включительно в какой-либо ветви нет точки вмешательства, адаптер сохраняет строку этой сети, помечает F1–F3 как недоступные и применяет прежнюю поправку 0,05/37 к остальным условиям.

Для пилота замените `confirm` на `dev` в путях и аргументах, добавьте `--archive artifacts/n713-bundle` к аудиту. Пилот сверяется с исходными `data/blocks.csv.gz`, `data/decisions.csv.gz`, `results/challenge.csv` и `results/proposed_dev.csv`. На Ubuntu использован `artifacts/n78-runtime/python/bin/python3.12`.

Прогон сохраняет одну контрольную точку с подписью на сеть. При наличии `manifest.json` и отсутствии `complete.json` дождитесь выхода прежнего процесса и повторите `run` в том же каталоге с `--resume`. При наличии `complete.json` начните с `verify`. Для повторного анализа задайте новые пути вывода.

В `raw` лежат ленты, обе команды и оба вклада в возврат, 64-эпизодные блоки, полные снимки и отдельные журналы вмешательств. `decisions.csv.gz` хранит вклады в восьмых со сдвигом 16 перед записью в hex. Снимок содержит образ 16 буферов по 124 байта, номер следующего эпизода и подпись общей ленты. Тариф задаётся внешней средой, включая платную фиксацию `motor` и бесплатное второе измерение `cross`. Для `yoked` первые команды читаются из траектории `parts`. `forks.jsonl.gz` хранит общий образ до второго решения, команды и выплаты обеих ветвей до конца опыта, а также подписи конечной памяти.

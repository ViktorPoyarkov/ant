# ANT N7.4 · воспроизведение и данные

[Задание](../../research/n7/n74_brief/ANT_N74_RESEARCH_TASK.md) · [Протокол](n74_protocol.md) · [Фиксация до подтверждения](n74_freeze.md) · [Результаты](n74_results.md)

Подтверждение выполнялось на ревизии `caf73366456358ebc29b9ae3612feb2f21b4b074`. Для разработки использована `e597970c316117922d479177cb590d7c7c154824`. Входные данные N7.3 закреплены в `ea5c58dfb757cc45f35c7176f894e273ae280cc6`.

## Проверка архивного пилота

Из корня проекта. Используйте стандартную установку Python, чтобы дочерний unittest мог импортировать тесты из каталога поставки. Для Windows в этой проверке использовался CPython 3.12.14, для Linux — 3.14.4.

```sh
python -B research/n7/n74_brief/verify.py --repo . --workers 6
```

Проверяются хеши 13 файлов, 13 тестов, 76 800 прогнозов N7.3 вместе с подписями входов и побайтовое совпадение шести таблиц пилота. Чтобы сохранить отдельную копию полученных таблиц, выполните `python -B research/n7/n74_brief/pilot.py . artifacts/n74-pilot-replay --workers 6`.

## Подтверждающие ленты, прогнозы и анализ

На обеих машинах применён CPython 3.14.4. Здесь `python` означает этот интерпретатор. Для Windows использовался нативный x86‑64, для сервера — Linux x86‑64 в Ubuntu 26.04.1 LTS. Для генерации рисунков использован Matplotlib 3.10.8. Используйте новые имена выходных каталогов при повторном расчёте.

```sh
python -B -m unittest discover -s tests -v
python -Bu -m ant.n74.experiment run artifacts/n74-confirm-v1 --split confirm --workers 6
python -B -m ant.n74.experiment verify artifacts/n74-confirm-v1 --split confirm --states
python -B -m tools.n74_signature sign artifacts/n74-confirm-v1 artifacts/n74-confirm-signature-v1.json --split confirm
python -B -m tools.n74_analyze artifacts/n74-confirm-v1 artifacts/n74-confirm-analysis-v1 --split confirm
python -B -m tools.n74_audit artifacts/n74-confirm-v1 --split confirm --oracle-workers 2
python -B -m tools.n74_examples examples artifacts/n74-confirm-v1 artifacts/n74-examples-confirm-v1.json
python -B -m tools.n74_figures artifacts/n74-confirm-analysis-v1/summary.json artifacts/n74-figures
```

Разработка использует `--split dev`, каталог `artifacts/n74-dev-v2` и отдельные имена выходных файлов. Аудит разработки дополнительно читает сохранённые прогнозы N7.3 и архивные таблицы из репозитория. При прерванном расчёте без `complete.json`, после остановки предыдущего процесса, к исходной команде `run` добавляется `--resume`. Готовые сети загружаются по номерам из контрольных точек. Готовое подтверждение с `complete.json` начинается с команды `verify`.

Для межплатформенной сверки перенесите два файла подписей и выполните `python -B -m tools.n74_signature compare windows.json linux.json comparison.json`. Подписи включают SHA-256 каждой распакованной таблицы, размер и каноническую подпись снимков после восстановления. Если доступен полный набор с обеих машин, `python -B -m tools.n74_compare WINDOWS_FULL LINUX_FULL comparison_full.json --split confirm` также проверяет расхождения по строкам. Влияние возможных численных отличий проверяется по знаку и по порогам 0,10, 0,15 и H_W.

## Состав материалов

- [Разработка](../../results/n7/n74/dev) и [подтверждение](../../results/n7/n74/confirm) содержат таблицы по группам и по сетям, метрики памяти, контроли, частоты подавления и подробную диагностику T. В `primary.json` лежит вывод исходного скорера. `summary.json` добавляет парные эффекты, распределения и траектории.
- [Сверка платформ](../../results/n7/n74/platforms) содержит подписи каждой машины, сопоставление снимков, журналы проверок и замеры двух чтений. [Примеры](../../results/n7/n74/confirm/examples.json) содержат все 16 голосов, признаки доступности свидетельств и повторную оценку того же кадра.
- Полные наборы лежат в `ANT/artifacts/n74-dev-v2` и `ANT/artifacts/n74-confirm-v1` в рабочей копии Windows, а также в `~/research/ANT/artifacts/` на Ubuntu. [Манифест разработки](../../results/n7/n74/dev/complete.json) и [манифест подтверждения](../../results/n7/n74/confirm/complete.json) перечисляют все файлы полных наборов, включая крупные части `raw/` и `snapshots/`. Эти части хранятся в каталогах расчёта на обеих машинах. Опубликованные таблицы совпадают с соответствующими файлами Windows.
- В `raw/<первый_seed>.csv.gz` каждая строка представляет одну пробу с номером сети, сценарием, фазой, шагом, образом, повтором, знаком эффекта, истинным результатом, подписью ленты и сырыми прогнозами. H15 и H_W пользуются колонкой H с собственными порогами. В `snapshots/<первый_seed>.jsonl.gz` содержатся полные состояния в обратимом кодировании, включая SHA-256 родителя, SHA-256 восстановленного состояния, подпись истории и локальное время. `ant.n74.states.expand` восстанавливает состояния последовательно из JSONL. `verify --states` проверяет все части. Таблицы `failures/` содержат 16 строк на потерянную пробу T.
- Файлы `networks/*.json.gz` в полных наборах являются контрольными точками отдельных сетей. В отчётном `networks.csv.gz` одна строка соответствует сети и чтению. Для перепроверки первичного решения достаточно распаковать `networks.csv.gz` и передать его в `research/n7/n74_brief/score.py` с `--split confirm` или `--split dev`.

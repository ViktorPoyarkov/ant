# ANT N7.3 · воспроизведение

[Отчёт](n73_results.md) · [Задание](../../research/n7/n73_brief/ANT_N73_RESEARCH_TASK.md) · [Формулы](n73_protocol.md) · [Фиксация](n73_freeze.md) · [Журнал изменений](n73_changes.md) · [Данные](../../results/n7/n73)

Команды выполняются из корня Git-копии ANT. Для R, A, B, C и статистики нужна стандартная библиотека. Для полного сопоставления Windows и Linux использован CPython 3.14.4. Отладка и историческая сверка на Windows также выполнены на CPython 3.12.14. На Windows переносимый CPython хранится в локальном каталоге artifacts. Проверена SHA-256 дистрибутива из списка файлов публикации Python. [CPython 3.14.4](https://www.python.org/downloads/release/python-3144/)

## Историческая сверка и тесты

Распакуйте пользовательский ANT_N73_CODEX.zip в новый каталог artifacts/n73-bundle. Хеш ZIP указан в [обзоре результатов](n73_results.md). Скрипт проверяет целостность оригинальных файлов перед воспроизведением.

```bash
python -Bu artifacts/n73-bundle/verify_bundle.py --replay artifacts/n73-bundle-replay --workers 6
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s research/n7/n73_brief -p test_score.py -v
```

Первые две команды проверяют автономные и проектные тесты по отдельности. Архив содержит исходную N7.2 диагностику, включая расчёт квот двумя способами. Скрипт полной сверки сравнивает все 11 результатов, лабораторию и таблицу продлений.

Перенос R проверяется отдельно на обеих исторических выборках. Используйте новые имена каталогов.

```bash
python -Bu -m ant.n73.experiment run artifacts/n73-transfer-old --split old --workers 6
python -Bu -m ant.n73.experiment run artifacts/n73-transfer-pilot --split old_pilot_holdout --workers 6
python -B -m tools.n73_history artifacts/n73-bundle artifacts/n73-transfer-old artifacts/n73-transfer-pilot artifacts/n73-history.json
```

## Новые серии

Протокол содержит оба набора номеров. Параметры основной серии зафиксированы до её открытия. На одной машине можно подтвердить тот же результат, но единица наблюдения остаётся сеть. Для подтверждения разрешено менять число рабочих процессов.

```bash
python -Bu -m ant.n73.experiment run artifacts/n73-dev --split dev --max-new 3
python -Bu -m ant.n73.experiment run artifacts/n73-dev --split dev --workers 6 --resume
python -B -m tools.n73_manifests replay artifacts/n73-dev --split dev --workers 3
python -B -m tools.n73_analyze artifacts/n73-dev artifacts/n73-dev-score --split dev
python -Bu -m ant.n73.experiment run artifacts/n73-confirm --split confirm --workers 6
python -B -m tools.n73_analyze artifacts/n73-confirm artifacts/n73-confirm-score --split confirm
python -B -m tools.n73_manifests replay artifacts/n73-confirm --split confirm --workers 2
```

Команда с `--max-new 3` используется для проверки возобновления на разработке. Затем тот же каталог продолжается с шестью процессами, первые три сети пересчитываются отдельно с тремя процессами. Для прерванного запуска проверьте отсутствие активного процесса и файла complete.json, затем повторите команду с `--resume`. Каждая сеть сохраняется атомарно. Используются контрольные суммы состояния, данных, источников и протокола. При наличии complete.json проверяйте эксперимент без запуска. Повтор после изменения справочных файлов может дать другое поле revision в manifest.json при той же подписи расчётов.

```bash
python -B -m ant.n73.experiment verify results/n7/n73/confirm --split confirm
python -B -m ant.n73.experiment verify artifacts/n73-confirm --split confirm
python -B -m ant.n73.experiment verify results/n7/n73/dev --split dev --compare artifacts/n73-dev
python -B -m tools.n73_crosscheck results/n7/n73/confirm results/n7/n73/linux/confirm results/n7/n73/platform_comparison.json
```

В манифесте complete.json записаны SHA-256 распакованных CSV и число строк. У GZIP время создания зафиксировано, сжатые байты могут зависеть от библиотеки. Строгая сверка с `--compare` показывает первую несовпавшую строку. Для двух таблиц B есть отдельная построчная сверка `tools.n73_crosscheck`. На CPython 3.14.4 в lamp.csv.gz первая разница обнаружена на строке 5 532, brier 0,3090218591395922 против 0,30902185913959224. В lamp_commands.csv.gz первая разница обнаружена на строке 7 008, brier 0,26282293349616914 против 0,2628229334961692. Другие таблицы подтверждения совпали после распаковки. [Построчная сверка](../../results/n7/n73/platform_comparison.json)

Основные таблицы содержат идентификаторы лент. Каноническое описание ленты приведено в разделе о подписи. Повтор для крайних номеров подтверждающего диапазона сравнивает исходные пробы, отдельные ленты и прочие данные каждой из двух сетей. [Формулы](n73_protocol.md)

## Как читать файлы

Одинаковая схема применяется в отладке и подтверждении. В папке primary лежит per_network.csv с метриками по целым сетям. Контрольный скорер получает распакованный primary.csv и приложенный protocol.json. Комбинации 00 и 01 считывайте как строки с ведущими нулями. [Подтверждение](../../results/n7/n73/confirm) · [Отладка](../../results/n7/n73/dev)

| CSV | Значение |
|---|---|
| primary | Предварительные пробы N, G, H с подписью общего входа, 2 400 строк на сеть |
| dynamics | Сценарий, этап, момент, вариант, комбинация, объём и числители проб. Hit считает верный сильный ответ, strong любой сильный, acts_both правильные решения при обеих температурах |
| recovery | Длительность восстановления по обеим одиночным пробам, число различающих эпизодов и признак достижения |
| alive | Число живых записей первого наблюдения W у сети в пяти возрастах |
| budgets | Слоты, живые записи, число назначений, максимум по клетке и блоку, подпись квоты, пакеты и повторные источники. Cross принадлежит внешнему измерителю |
| identifiable | Сколько портов могут сравнивать две величины по двум собственным символам, до и после раздельного предъявления. Есть режимы с шумом и без |
| transfer | Вариант R, фаза, квота, удержание, ошибки P, полезные возможности S и позднее принятие. В stress те же поля на учащённой ленте |
| lamp | Квадрат ошибки вероятности по фазам и окнам. Прогнозы подаются до результата |
| lamp_commands | Четыре управляемые комбинации в каждой фазе, счётчик и ошибка до результата |
| lamp_frozen | Замороженные проверки одной лампы и одного нагревателя, прогноз и решение |
| context | Ошибка появления X и результаты выбора по фактическим предложениям с их знаменателями |
| context_frozen | Частота X, физический прогноз и решение при обеих температурах на одном снимке |

В R p_wrong считает неправильный знак обычного образа среди p_n. S_good и s_missed считают полезные возможности и отказы в своей температурной траектории. Late и late_n относятся к приёму прежнего редкого образа после смены. Late_sign и late_strong относятся к отдельным пробам с 96-го эпизода. N_fp и n_offer содержат сильные реакции и возможности на фон. Frozen_false, frozen_miss, frozen_useful и frozen_n относятся к повтору тех же предложений с фиксированным отклонением ±2. На обоих тепловых режимах физический эффект одного предложения сохраняется.

## Рисунки и примеры

```bash
python -B -m tools.n73_trace artifacts/n73-confirm-score/summary.json artifacts/n73-traces
python -B -m tools.n73_figures artifacts/n73-confirm-score/summary.json artifacts/n73-traces artifacts/n73-figures
```

Для второй команды использован Matplotlib 3.10.8 с DejaVu Sans. Ключ `--check` сравнивает SVG, построенные в той же среде. Оба примера из задания относятся к минимуму и максимуму A4. Опубликованный CSV хранит предварительные прогнозы, число сравнений и относительный вес короткого и расширенного правила по эпизодам в A → B.

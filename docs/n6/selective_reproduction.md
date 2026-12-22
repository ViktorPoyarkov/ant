# ANT N6.8 · воспроизведение выборочной проверки

[Отчёт](selective_results.md) · [Протокол](selective_protocol.md) · [Пилот](selective_pilot.md) · [Дополнительный анализ](selective_diagnostics.md) · [Программы](../../ant/n68)

Рабочий каталог — корень Git-копии ANT. Все расчёты используют стандартную библиотеку Python. На Windows применялся CPython 3.12.14, на сервере Linux — 3.14.4. Исходное приложение подготовлено на Linux с 3.12.16. Для его программ требуются включённые assert. Указывайте новые каталоги вывода. Число workers можно уменьшить. Два запуска на разных машинах с одинаковыми номерами проверяют воспроизводимость и сохраняют исходный размер выборки.

## Проверка опубликованных результатов

```bash
python -B -m unittest discover -s tests -v
python -B -m tools.verify_n67
python -B -m tools.n67_diagnostics verify
python -B -m tools.n67_figure verify
python -B -m tools.verify_n68
python -B -m tools.n68_roles verify
python -B -m tools.n68_costs verify
python -B -m tools.n68_attribution verify
python -B -m tools.n68_history verify
python -B -m tools.n68_context verify
python -B -m tools.n68_figure verify
```

В проекте 249 тестов ANT. Тесты приложений выполняются отдельно, 12 для N6.6 и 10 для N6.7. В этой серии не менялись исходные правила legacy и не запускалась отдельная сверка с VB. Верификатор N6.8 проверяет также архивные сводки, повторяет выбор по пилоту, сверяет ограничения памяти, код и конфигурацию, полноту и парность всех строк и пересчитывает основной анализ. Прежняя функция интервалов N6 повторно вычисляет оба критерия, разности с контролями и все 80 защит. Для сверки только исходного приложения и пилота доступен режим `--pilot-only`.

## Как повторить присланную диагностику N6.7

[Исходные материалы](../../research/n6/n67_probes) опубликованы с сохранением байтов. [Отдельная записка](../../research/n6/n67_probes/ANT_N67_REVIEW.md) совпадает с вложенной. SHA-256 архива ANT_N67_PROBES.zip — `de718b3a2adf7b43bef002ed6d18e1a18e0c67a8d2448f568fee1664e2ce30eb`. Сам архив и промежуточные ленты остаются вне Git. Предыдущая версия — [77a5134](https://github.com/ViktorPoyarkov/ant/commit/77a5134f9dc18b1e560b4a0ba438c988a8781c5b).

```bash
python -B research/n6/n67_probes/generate.py artifacts/n67-cache-v1 --workers 6
python -B research/n6/n67_probes/forks.py artifacts/n67-cache-v1 artifacts/n67-probes-v1 --workers 6
python -B research/n6/n67_probes/analyze.py artifacts/n67-probes-v1
python -B -m tools.verify_n68 --pilot-only --probes artifacts/n67-probes-v1 --cache artifacts/n67-cache-v1
python -B -m tools.n68_replay artifacts/n67-cache-v1
```

Приложение повторно обучает 32 сети 140000–140031 в двух средах. Сверены 13 контрольных сумм, 192 записи исходной серии, 2405 завершённых двойных проверок, 11 433 оценки на полных горизонтах и 16 ответвлений с потактовым пересчётом. На сервере восстановленные файлы совпали с вложением побайтно. Команда для строгого сравнения — `python -B research/n6/n67_probes/check.py artifacts/n67-probes-v1`.

На Windows побайтно совпали replication.csv и decisions.csv. В effects.csv разошлись 204 числа максимум на 1,78 × 10⁻¹⁵, в summary.json — 81 число максимум на 3,47 × 10⁻¹⁸. Сравнение в tools.verify_n68 допускает 10⁻¹² для чисел сводки и трёх полей эффектов brier, pos_sum и neg_sum. Остальные поля CSV сверяются точно.

Последняя команда — дополнительный независимый расчёт. Для 32 номеров × 2 среды × 7 источников × 9 политик пересчитываются решения и счётчики по отдельным тактам. На четырёх лентах с номерами 140000 и 140031 восстанавливаются по 101 точке кривой случайного отбора и по четыре полных варианта прогноза через Prefix.tick. Сверяются все окна и общий для политик порог восстановления.

## Пилот и ранее использованные сети

[Версия 9393ad5](https://github.com/ViktorPoyarkov/ant/commit/9393ad51946c0b6b0df1ac8c9bce194e81e6cd72) фиксирует выбор между E, R и ER на 24 независимых сетях. Отдельно рассчитаны прежние gate и repeat и контроль без ограничения AC. В [публикации пилота](../../results/n6/selective-pilot) 1440 строк. Файл trajectories.json содержит 24 ряда по 101 счётчику замен. На каждом номере порядок соответствует сетке от 0 до 1 с шагом 0,01.

```bash
python -B -m tools.n68_pilot run artifacts/n68-pilot-v1 --workers 6
python -B -m tools.n68_roles run artifacts/n68-roles-v1 --workers 2
python -B -m tools.n68_costs run artifacts/n68-costs-v1 --cache artifacts/n67-cache-v1
python -B -m tools.n68_attribution run artifacts/n68-attribution-v1 --cache artifacts/n67-cache-v1
python -B -m tools.n68_history run artifacts/n68-history-v1 --cache artifacts/n67-cache-v1
```

При повторении проверки готовых папок вместо run укажите verify. Аргументы workers и cache для проверки не нужны. Чтобы сопоставить таблицы с публикацией, можно применить такой код из корня ANT.

```python
from pathlib import Path
from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
import csv

for name in ("pilot", "roles", "costs", "attribution", "history"):
    src = Path("results/n6") / ("selective-" + name)
    dst = Path("artifacts") / ("n68-" + name + "-v1")
    compare(load_rows(src), load_rows(dst))
    compare(read(src/"summary.json"), read(dst/"summary.json"))
    if name == "pilot":
        compare(read(src/"trajectories.json"), read(dst/"trajectories.json"))
    if name == "roles":
        with (src/"decisions.csv").open(encoding="utf8") as a, (dst/"decisions.csv").open(encoding="utf8") as b:
            compare(list(csv.DictReader(a)), list(csv.DictReader(b)))
```

- [Проверка ролей](../../results/n6/selective-roles) на 140000–140031 содержит отдельные строки для семи источников и для всей сети в каждом из четырёх сценариев каждой среды. Всего 12 288 строк. Пустой source соответствует политике всех отправителей. Targets — битовая маска наблюдаемых получателей. Идентификатор neighbor сохраняется при смене сценария. В decisions.csv — история завершённых проверок repeat. Сценарий repeat и политика repeat различаются полями case и model.
- [Проверка цены ошибок](../../results/n6/selective-costs) на тех же 32 номерах содержит 384 строки. В этой таблице changes относится к семи видимым источникам. Поля miss и false соответствуют долям пропусков и ложных сигналов фокуса на соответствующих тактах. В ER_minus_model положительная разность ошибок указывает на преимущество сравниваемой ветви над ER.
- [Вклад источников](../../results/n6/selective-attribution) разделяет фокус и остальные шесть источников на 256 комбинациях. [История входов](../../results/n6/selective-history) разделяет ленты по точному такту второй смены и возврата на 512 комбинациях. Обе команды проверяют крайние комбинации по предыдущей опубликованной таблице. Это повторное использование тех же 32 сетей.

## Подтверждение N6.8

[Коммит c00d0be](https://github.com/ViktorPoyarkov/ant/commit/c00d0be3f33650888dac52c1d4bb1c8e6bf4da6f) фиксирует код, результаты пилота, параметры и критерии до запуска. Протокол требует 256 полных сетей 160000–160255, 10 условий и шесть вариантов в каждом. Всего 15 360 строк.

```bash
python -B -m ant.n68.experiment run artifacts/n6-selective-v1 --workers 7
python -B -m tools.verify_n68 --compare artifacts/n6-selective-v1
python -B -m tools.n68_context verify --input artifacts/n6-selective-v1
python -B -m tools.n68_figure verify
```

После сбоя и выхода прежнего процесса повторите первую команду с параметром `--resume`. Для каждого номера в seeds есть атомарная запись с контрольной суммой. Проверяются параметры и исходный код. Файл complete.json создаётся после итогового пересчёта. Свой прогон можно проверить автономно командой `python -B -m ant.n68.experiment verify artifacts/n6-selective-v1`. Для одновременной сверки с повторением присланного опыта добавить к tools.verify_n68 параметры `--probes artifacts/n67-probes-v1 --cache artifacts/n67-cache-v1`.

[Конфигурация](../../results/n6/selective/config.json) · [Манифест](../../results/n6/selective/manifest.json) · [Контрольные суммы](../../results/n6/selective/complete.json) · [CSV](../../results/n6/selective/metrics.csv) · [Сводка](../../results/n6/selective/summary.json) · [Дополнительные сравнения](../../results/n6/selective_context.json)

- Ключ строки — seed, case, model. Candidate обозначает ER. Поля tape, inputs и cues сверяют генератор, внутренние траектории и собственные признаки. Messages и wires идентифицируют исходящие сообщения и доставленные входы. Skips хеширует маски пропусков всех 16 клеток, по 128 бит на каждую. Маски candidate и skip должны совпасть в точности.
- Changes и proposals считают принятые замены и первые победы. Skipped — окна, занятые повторной проверкой или пропущенные в контроле. Early — немедленные сильные замены в ветвях E и ER. Sparse — принятия при 1–3 различиях и положительном втором выигрыше. Lost_hits и false_added суммируют соответственно положительные части снижения попаданий и прироста ложных импульсов AC в окне принятия относительно действовавшего правила. Для delay решение обязательно и второй результат может быть отрицательным. Это локальные счётчики окон сравнения. Фактическая передача по всем тактам измеряется полями ac_pulses и bd_pulses.
- E0 и e1 — первая смена и возврат. E2 и далее — пары границ последующих источников. Start — такт от нуля. N и absent — числа наблюдений с истинным AC и без него, positive и negative — соответствующие Brier. Bound задан по двум предыдущим полным блокам gate. Time ограничено 1024 тактами, reached показывает состоявшееся восстановление. Пустые значения означают отсутствие события.
- В summary раздел late использует разность «контроль минус ER», guards и timing — «ER минус gate». Wins считает строго положительные разности. В selective_context отдельно рассчитаны защиты repeat по тем же данным и парные разности для пилотных факторов. Код рисунков генерирует SVG из итоговых таблиц без ручного редактирования.

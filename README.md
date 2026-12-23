# ANT · Adaptive Neural Tissue

**N7.3 · Проверка первого объяснения.** На 256 новых сетях пройдены 5 из 6 условий. H уменьшил ложные ответы на одиночный спутник с 44,32% до 33,03%. После смены правила ошибка через 32 эпизода составила 24,93% при допуске 15%. Включены перенос R, опыт с лампой и опыт с ожидаемостью. [Отчёт](docs/n7/n73_results.md) · [Протокол](docs/n7/n73_protocol.md) · [Воспроизведение](docs/n7/n73_reproduction.md) · [Данные и графики](results/n7/n73)

**[N7.2 · Что запоминать и когда действовать](docs/n7/separation_results.md).** На 256 новых сетях отбор повторных физических эффектов обоих знаков пользы улучшил сохранение с 55,44% до 80,73%. Постоянная отмена записей привела к ошибкам на обычных образах. Выполнены 8 из 16 условий, базой остаётся fixed с выбором по знаку. [Лаборатория](results/n7/separation_lab.html) · [График](results/n7/separation.svg) · [Все решения](docs/n7/separation_decisions.md) · [Протокол](docs/n7/separation_protocol.md) · [Код](ant/n72) · [Воспроизведение](docs/n7/separation_reproduction.md) · [Присланная диагностика N7.1](research/n7/diagnostics/ANT_N71_REVIEW.md).

**[N7.1 · Когда продлевать память о редком событии](docs/n7/retention_results.md).** На 256 новых сетях продление по повтору и пользе снизило среднее отклонение температуры на 2,68% относительно срока 40. После обмена ролями отказ от старой реакции занял 65,47 эпизода вместо 39,84. Выполнены 5 из 13 условий. Сохраняем фиксированный срок в этой задаче. [Лаборатория](results/n7/retention_lab.html) · [График](results/n7/retention_intervals.svg) · [Протокол](docs/n7/retention_protocol.md) · [Данные](results/n7/retention-confirm) · [Воспроизведение](docs/n7/retention_reproduction.md).

**[N7.0 · Как нейтральный образ приобретает значение](research/n7/pilot/ANT_N7_REPORT.md).** Пять серий исходного пилота повторены на Windows и Linux. Сохранённый переход Б → А позволил выбрать действие по Б после смены физического эффекта А в 96,61% проб. [Исходная лаборатория](research/n7/pilot/ANT_N7_LAB.html) · [Код и таблицы](research/n7/pilot).

**[N6.8 · Когда принимать новое правило](docs/n6/selective_results.md).** На 256 новых сетях ER снизил позднюю ошибку в mixed ABA на 2,07% относительно gate и сохранил 97,3% среднего выигрыша repeat. Выполнены 32 из 80 защитных условий. При истинных AC ни одно из 36 условий не прошло. Оставляем gate с prefix_half. [График](results/n6/selective_intervals.svg) · [Все защиты](results/n6/selective_guards.svg) · [Роль соседей и цена ошибок](docs/n6/selective_followup.md) · [Воспроизведение](docs/n6/selective_reproduction.md).

**[N6.7 · Повторная проверка правила передачи](docs/n6/recheck_results.md).** На 256 сетях повторная проверка снизила поздний Brier в шумной среде mixed ABA на 2,35%. При второй смене ухудшился прогноз истинных AC. Пройдены 33 из 80 защитных проверок. Базовым остаётся gate с prefix_half. [График](results/n6/recheck_intervals.svg) · [Протокол](docs/n6/recheck_protocol.md) · [Воспроизведение](docs/n6/recheck_reproduction.md).

**[N6.6 · Короткая память импульсов](docs/n6/prefix_results.md).** На 256 сетях при обучении всех клеток прошли 15 условий из 15. Средняя поправка с весом ½ снизила ошибку относительно уровней на 0,17% в mixed и на 4,77% в balanced. При обучении одной позиции оба критерия замены port не выполнены. [График](results/n6/prefix_intervals.svg) · [Протокол](docs/n6/prefix_protocol.md) · [Воспроизведение](docs/n6/prefix_reproduction.md).

**[N6.5 · Память о локальном входе](docs/n6/port_results.md).** На 256 сетях постоянный адрес одиночного сигнала снизил общую ошибку на 9,18% в balanced и на 1,22% в mixed. В mixed при обучении всех 16 клеток выиграли прежние уровни. У trust превышен допуск при отсутствии AC. [График](results/n6/port_comparisons.svg) · [Протокол](docs/n6/port_protocol.md) · [Воспроизведение](docs/n6/port_reproduction.md).

**[N6.4 · Число голосов](docs/n6/field_results.md).** На 256 сетях при редкости, шуме и смене контактов три уровня снизили общую ошибку на 10,03% при неизменных сообщениях. В balanced ухудшился прогноз истинных AC. [График](results/n6/field_comparisons.svg) · [Воспроизведение](docs/n6/field_reproduction.md).

**[N6.3 · Когда приостановить передачу](docs/n6/guard_results.md).** На 256 независимых сетях быстрая пауза снизила ошибку соседей на истинных редких AC после возврата с 0,23238 до 0,21838. При постоянном шуме потеря превысила допуск. Общее условие не выполнено. [Протокол](docs/n6/guard_protocol.md) · [График допусков](results/n6/guard-confirm/safeguards.svg) · [Воспроизведение](docs/n6/guard_reproduction.md). Проверка — `python -m tools.verify_n63`.

**[Итоги ANT 0.4](docs/n6/results.md).** После скрытой смены контактов локальная проверка сообщения снизила накопленную ошибку соседей с 54,99 до 44,84 относительно непрерывной передачи. Общий критерий не пройден из-за ошибки на редких событиях после возврата. В [отдельном разборе](results/n6/rare_return.json) основной средний вклад пришёлся на историю таблиц получателей. [Исходная записка](research/n6/diagnostics/ANT_0.4_RESEARCH_NOTE.md) · [Протокол](docs/n6/protocol.md) · [Все проверки и воспроизведение](docs/n6/reproduction.md). Сверка результатов — `python -m tools.verify_n6`.

**[Итоги ANT 0.3](docs/n5/summary.md).** На 8×8 обе полезные цели из восьми найдены на 1 024 из 1 024 позиций чистой среды. Получатель извлёк информацию из импульса без номера цели. Пространственная специализация не подтверждена. Сверить опубликованные результаты можно командой `python -m tools.verify_n5`.

```bash
python -m ant.n5scale.experiment verify results/n5/scale
python -m ant.n5scale.experiment run artifacts/repeat-scale --workers 4
python -m ant.n5scale.experiment verify results/n5/scale --compare artifacts/repeat-scale
```

**План 0.3 · N5.** В независимой серии на 200 решётках 4×4 сообщение соседа снизило ошибку Brier с 0,062841 до 0,005058. Гибкая передача уже давала 0,005308. Сопоставимые пары устойчивых ролей нашлись в 9% сетей при требовании 80%. [План 0.3](ANT_IMPLEMENTATION_PLAN_v0.3.md) · [Протокол](docs/n5/a2_protocol.md) · [Результаты A2](docs/n5/a2_results.md).

**База 0.2.** Python-порт режимов с учителем (N0) и без учителя (N1) из «Факторы в тексте» по предоставленному снимку Алексея Редозубова. В эксперименте N2 одна клетка прогнозирует следующий бит локального сигнала.

**N4 · взаимодействие клеток.** Один своевременный бит снизил Brier получателя с 0,1129 до 0,0129. На решётке 32×32 после обмена памятью между приёмниками разных полей их ошибка выросла с 0,0123 до 0,2071. Условия на позициях заданы экспериментатором. [Проверка контакта](docs/n4_pair_results.md) · [Решётки, перенос памяти и ограничения](docs/n4_grid_results.md).

**N3 · сохранение и возврат навыка.** На 30 новых seed одна клетка после смены среды вернулась к знакомому правилу с Brier 0,0647 против 0,1360 при первом знакомстве. Удаление сохранённой маски повысило ошибку во всех 22 случаях с контролем близкого возраста. На случайном сигнале остаются ложные закрепления. [Протокол](docs/n3_protocol.md) · [Результаты, контрольное удаление и ограничения](docs/n3_results.md).

В [опыте N2.1–N2.5](docs/readout_results.md) правило `gain` опередило онлайн-частоту и замороженную копию на обоих чистых потоках. В конце B в ABA Brier снизился с 0,1871 до 0,0259 по сравнению с исходным ответом. На редких событиях ошибка выросла. [Протокол N2.1–N2.5](docs/readout_protocol.md).

В [опыте с пятью участками](docs/memory_results.md) квоты по 25 мест снизили ошибку на редких событиях по сравнению с общим пулом из 125 мест. Эффект заметен при нагрузке, когда участок с нужной парой получает мало предложений. На восьми входах при общем запрете дубликатов преимущество не установлено.

Для опытов на тексте откройте [план 0.2](ANT_IMPLEMENTATION_PLAN.md) и [интерактивный отчёт](results/ANT_pilot.html). Отчёт можно открыть локально в браузере. В нём видны все 200 отложенных примеров для одной карты на 60000 точек. Переключение между 200 и 1000 шагами сохраняет одно и то же окно. На 1000-м шаге полностью совпало окно № 71. Показатель 44,8% означает долю восстановленных единиц за весь контрольный набор.

## Быстрая проверка

Из каталога ANT запустите Python 3.11 или новее. Внешние пакеты и доступ к сети не нужны.

```bash
python -m unittest discover -s tests -v
python -m ant.demo
```

В Windows вместо python можно использовать py -3.12. Для тестирования достаточно распакованного комплекта. Демонстрация выдаёт 18 строк JSON. На шаге 7 должны остаться две маски по четыре рецептора. На шаге 17 оба кластера закрепляются, на шаге 18 сумма равна 2, выход равен 1. Ожидаемая трасса доступна в [results/demo.jsonl](results/demo.jsonl).

## N5 · проверка самостоятельного разделения функций

После [переноса A0 и A1](docs/n5/a1.md) на периодической решётке проверены число импульсов, обратный запрос, устойчивость выбора и причинный вклад групп. [Решение по критериям](docs/n5/a2_results.md) · [Состояние исследований](RESEARCH_STATUS.md).

![Критерии A2 и смена приоритетов](results/n5/a2-dynamics/decision.svg)

Эти команды проверяют опубликованные таблицы, выбор до независимой серии и дополнительный повтор истории приоритетов.

```bash
python -m ant.n5.analysis pilot results/n5/a2-pilot
python -m ant.n5.analysis confirm results/n5/a2-confirm --decision results/n5/a2-pilot/selection.json
python -m tools.n5_dynamics --workers 4
```

Полный повтор с новыми каталогами из корня Git-репозитория выполняется так.

```bash
python -m ant.n5.experiment pilot --out artifacts/repeat-a2-pilot --workers 4
python -m ant.n5.analysis pilot artifacts/repeat-a2-pilot --write --compare results/n5/a2-pilot
python -m ant.n5.experiment confirm --out artifacts/repeat-a2-confirm --workers 4 --decision artifacts/repeat-a2-pilot/selection.json
python -m ant.n5.analysis confirm artifacts/repeat-a2-confirm --decision artifacts/repeat-a2-pilot/selection.json --write --compare results/n5/a2-confirm
```

Если расчёт прерван, повторите команду `ant.n5.experiment` с теми же параметрами и ключом `--resume`. Программа проверит конфигурацию и код, сохранит готовые seed и досчитает недостающие. Для графика с Matplotlib выполните `python -m tools.plot_n5 artifacts/decision.svg`.

## N5-C1 · проверка закрепления

На случайных равновероятных целях проверка на следующих 64 шагах снизила число потоков с ложной памятью с 22 до 2 из 30. При возврате к редкому AC запас точности подтвердить не удалось. [Протокол](docs/n5/c1_protocol.md) · [Результаты и идентичность записей](docs/n5/c1_results.md).

```bash
python -m ant.n5c.experiment verify results/n5/c1
python -m ant.n5c.experiment run artifacts/repeat-c1 --workers 4
python -m ant.n5c.experiment verify results/n5/c1 --compare artifacts/repeat-c1
```

Для прерванной серии добавьте `--resume` к команде `run`. Завершённые серии защищены от перезаписи.

## N5-A3 · локальные прогнозы и обмен

Два предиктора N3 с памятью выбора и приёмника занимают 7 477 байт. При частично скрытых входах сообщение снизило Brier получателя с 0,107409 до 0,031660. [Протокол](docs/n5/sensors_protocol.md) · [Сравнение датчиков и объёма памяти](docs/n5/sensors_results.md).

```bash
python -m ant.n5sensor.experiment verify results/n5/sensors
python -m ant.n5sensor.experiment run artifacts/repeat-sensors --workers 4
python -m ant.n5sensor.experiment verify results/n5/sensors --compare artifacts/repeat-sensors
```

## N5-A3 · две маски для одной цели

На BD ИЛИ AH совместное чтение двух масок дало Brier 0,000048 против 0,140344 для одной. Для XOR с общим рецептором закрепление первой маски ограничило результат. [Протокол](docs/n5/multi_protocol.md) · [Отчёт и границы переноса](docs/n5/multi_results.md).

```bash
python -m ant.n5multi.experiment verify results/n5/multi
python -m ant.n5multi.experiment run artifacts/repeat-multi --workers 4
python -m ant.n5multi.experiment verify results/n5/multi --compare artifacts/repeat-multi
```

## N5-A3 · восемь каналов

При выборе из восьми целей датчики нашли обе предсказуемые цели на 256 из 256 позиций в чистой среде и 255 из 256 при искажениях. Получатель смог использовать один импульс без номера цели. [Протокол](docs/n5/eight_protocol.md) · [Результат и проверка на новых случайных целях](docs/n5/eight_results.md).

```bash
python -m ant.n5eight.experiment verify results/n5/eight
python -m ant.n5null.experiment verify results/n5/nullcheck
python -m ant.n5eight.experiment run artifacts/repeat-eight --workers 4
python -m ant.n5null.experiment run artifacts/repeat-nullcheck --workers 4
python -m ant.n5eight.experiment verify results/n5/eight --compare artifacts/repeat-eight
python -m ant.n5null.experiment verify results/n5/nullcheck --compare artifacts/repeat-nullcheck
```

## N5-A3 · распространение сигнала

На закрытой решётке 4×4 проверены задержка, дальность, насыщение, порог и цена активной ретрансляции. [Протокол](docs/n5/transport_protocol.md) · [Когда поле можно заменить логическим ИЛИ](docs/n5/transport_results.md).

```bash
python -m ant.n5field.experiment verify results/n5/transport
python -m ant.n5field.experiment run artifacts/repeat-transport --workers 4
python -m ant.n5field.experiment verify results/n5/transport --compare artifacts/repeat-transport
```

## N5-B · замена клетки

После обнуления памяти на решётке 4×4 точность новой клетки вернулась в допуск 0,01 Brier. В паре граница интервала превысила допуск. [Протокол](docs/n5/repair_protocol.md) · [Состояние соседей и цена переобучения](docs/n5/repair_results.md).

![Замена клетки и точность сети](results/n5/repair/trajectory.svg)

```bash
python -m ant.n5repair.experiment verify results/n5/repair
python -m ant.n5repair.experiment run artifacts/repeat-repair --workers 4
python -m ant.n5repair.experiment verify results/n5/repair --compare artifacts/repeat-repair
```

Построить график можно с Matplotlib командой `python -m tools.plot_n5_repair artifacts/trajectory.svg`.

## N4 · контакт и два локальных поля

В [парном опыте](docs/n4_pair_protocol.md) проверяем задержку, разрыв, перестановку импульсов, воспроизведение записи и независимую цель. На [решётках](docs/n4_grid_protocol.md) сравниваем одинаковые начальные клетки после разного локального опыта. Вклад групп проверяем отключением источников и блокировкой отдельных входов.

![Ошибка получателей в паре и на решётке 32×32](results/n4-grid/contact.svg)

Для проверки опубликованных измерений, хешей внешних лент и интервалов выполните две команды из корня проекта.

```bash
python -m ant.n4.pair --verify results/n4-pair
python -m ant.n4.lattice --verify results/n4-grid
```

Для полного повтора выберите новые каталоги. Команды со сравнением сверяют также хеши фактических входов. Последняя команда заново обучает клетки для дополнительной проверки реакции на второе поле.

```bash
python -m ant.n4.pair --out artifacts/n4-pair --workers 4
python -m ant.n4.pair --verify results/n4-pair --compare artifacts/n4-pair
python -m ant.n4.lattice --out artifacts/n4-grid --workers 4
python -m ant.n4.lattice --verify results/n4-grid --compare artifacts/n4-grid
python -m tools.n4_channels results/n4-grid --workers 4
```

Для построения графика с Matplotlib выполните `python -m tools.plot_n4 results/n4-pair results/n4-grid artifacts/n4.svg`. В самих опытах используется только стандартная библиотека Python.

## N3 · структурная пластичность и забывание

У клетки 128 мест, из них до 16 могут сохранять устойчивые правила. Для кандидатов используется история до 96 тактов. Спящие профили проверяются на новых наблюдениях. На пилоте из трёх способов подрезки выбран [фильтр F](docs/n3_selection.md). Независимая серия включает девять условий и 11 вариантов на каждом потоке.

![Скорость возврата к A и парное сравнение целевого и контрольного удаления](results/n3-confirm/recall.svg)

Из корня ANT эти команды заново проверяют хеши потоков, интервалы, идентичность профилей и 10 400 решений при возврате к A. Архив с текстом для N3 не нужен.

```bash
python -m ant.n3.analysis
python -m ant.n3.recall results/n3-confirm --workers 2
```

Для нового опыта выберите свободные каталоги. Команда с `--write` создаёт сводку в новом каталоге. Число рабочих процессов задаётся параметром `--workers`.

```bash
python -m ant.n3.experiment pilot --out artifacts/n3-pilot --workers 2
python -m ant.n3.experiment confirm --selection artifacts/n3-pilot/selection.json --out artifacts/n3-confirm --workers 2
python -m ant.n3.analysis --pilot artifacts/n3-pilot --confirm artifacts/n3-confirm --write
python -m ant.n3.recall artifacts/n3-confirm --out artifacts/n3-confirm/recall.csv --workers 2
python -m ant.n3.analysis --compare artifacts/n3-confirm
```

График строится командой `python -m tools.plot_n3 results/n3-confirm artifacts/n3.svg` с дополнительной библиотекой Matplotlib.

## Проверка данных и повтор опытов на тексте

Для чтения книги и исходников укажите свой архив aboutbrain-master.zip. В командах предполагается, что архив лежит рядом с папкой ANT. Распаковывать архив с VB или запускать программы из него не требуется.

```bash
python -m ant.audit ../aboutbrain-master.zip
python -m tools.verify ../aboutbrain-master.zip
python -m ant.pilot ../aboutbrain-master.zip --config configs/pilot.json --out artifacts/pilot
python -m ant.pilot ../aboutbrain-master.zip --config configs/lecture.json --out artifacts/lecture
python -m tools.verify ../aboutbrain-master.zip --root artifacts --html artifacts/report.html
```

Первая команда сверяет SHA-256 и выводит список файлов. Вторая независимо собирает контрольные входы и цели по абсолютным позициям и пересчитывает метрики приложенных ответов. Она не повторяет обучение. Две последующие команды заново обучают на 6000 и 60000 точек. Последняя команда сверяет четыре новых результата и составляет отчёт из них. Время пилота на этой машине составило 26–27 с для одной малой карты и 343 с для большой. При повторе выбирайте новое имя каталога, чтобы сохранить старые результаты.

Конфиг configs/original.json задаёт 60000 точек и 5000 + 5000 шагов. Во второй части создание кластеров отключено. Учёт ошибок, подрезка, консолидация и удаление продолжаются.

## Сравнение с VB

Базовая команда создаёт исходники проекта в новом каталоге без компиляции.

```bash
python -m tools.vb_parity ../aboutbrain-master.zip --out artifacts/vb-src
```

Для автоматического сравнения на машине с .NET SDK 8 и установленным пакетом платформы используйте команду ниже. Параметр --sdk задаёт основную версию установленного SDK, допустимы версии 8 и выше.

```bash
python -m tools.vb_parity ../aboutbrain-master.zip --sdk 8 --out artifacts/vb-run --run --layout results/pilot/seed-42/layout.json
```

Компаратор сравнивает `expected.txt` и `observed.txt` и сообщает первую различающуюся строку. Повторить сравнение можно командой `python -m tools.vb_parity --compare artifacts/vb-run/observed.txt`. Хеши источников и диапазоны строк записываются в `provenance.json`. С `--layout` добавляются первые 30 окон корпуса на общей карте, включая первые три байта, заменённые при декодировании. Для этой проверки временная копия корпуса сохраняется в каталоге прогона.

На .NET SDK 8.0.134 совпали 60 строк, включая ручную трассу, отрицательный шаг, пограничные и числовые пробы и первые 30 текстовых окон. Запуск исходного интерфейса на .NET Framework 4.5.2 остаётся отдельной проверкой.

На картах исходного размера сверяем также хеши упорядоченных записей кластеров N0 и четыре операции N1. При seed 42 совпали все [1 072 строки](results/parity-1000.json) расширенной трассы. На шаге 200 выход N0 пуст в обеих средах, первый ответ появился на шаге 297. На шаге 1 000 обе реализации получили 1 966 кластеров permanent_2.

```bash
python -m tools.vb_parity ../aboutbrain-master.zip --run --layout results/lecture/seed-42/layout.json --windows 1000 --n1-layout results/n1/seed-42/layout.json --out artifacts/parity-1000
```

## Длинный прогон M3-F

В [прогоне с seed 42](results/original/seed-42/summary.json) все пять проверок использовали одни и те же 200 окон с 5 637 целевыми единицами. На шагах 0, 200 и 1 000 совпали полные хеши состояния и ответы исходного пилота.

| Шаг | TP | FP | FN | Полнота | Micro-F1 | Точных окон | Кластеров |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 0 | 5 637 | 0% | 0 | 0 | 0 |
| 200 | 0 | 0 | 5 637 | 0% | 0 | 0 | 119 067 |
| 1 000 | 2 524 | 0 | 3 113 | 44,78% | 0,6186 | 1 | 212 485 |
| 5 000 | 4 867 | 79 | 770 | 86,34% | 0,9198 | 36 | 308 856 |
| 10 000 | 5 207 | 101 | 430 | 92,37% | 0,9515 | 72 | 90 700 |

На [обучающем потоке](results/original/seed-42/metrics.csv) micro-F1 за шаги 1…5 000 равен 0,7760, за шаги 5 001…10 000 — 0,9491. Во второй половине создано 0 кластеров. Число permanent_2 выросло с 36 732 до 68 355. Это один запуск на одной карте. Чтобы выделить эффект отключения создания, необходимо сравнение с продолжением создания на тех же входах.

![Контрольные ответы, поток, число кластеров, память и длина истории](results/original/m3.svg)

Прогон версии `52f3a22` занял 5 379 с при пиковом RSS 500,3 МиБ. В [замерах](results/original/seed-42/resources.csv) пик RSS записан с шага 0, длина истории доступна с шага 2 800. После восстановления из снимка на шаге 10 000 все 200 ответов совпали, хеш модели сохранился.

Для нового запуска выполните первую команду. Вторая нужна только при возобновлении прерванного расчёта. Последняя проверяет полученный каталог.

```bash
python -m ant.pilot reference/aboutbrain-master.zip --config configs/original.json --out artifacts/original --checkpoint-every 200
python -m ant.pilot reference/aboutbrain-master.zip --config configs/original.json --out artifacts/original --resume
python -m tools.verify reference/aboutbrain-master.zip --run artifacts/original/seed-42
```

Контрольная точка хранит состояние модели, позицию потока, метрики, границы журналов, хеши конфигурации, карты и архива. При возобновлении строки после сохранённого шага записываются заново. На Linux прогон измеряет пиковый RSS процесса. Для построения графика доступна команда `python -m tools.plot_m3 results/original/seed-42 artifacts/m3.svg` с дополнительной библиотекой Matplotlib.

## M4 · распознавание без учителя

```bash
python -m ant.n1 ../aboutbrain-master.zip --config configs/n1.json --out artifacts/n1
```

30 одиночных шагов с окном 5 и сдвигом 2 охватывают первые 60 позиций. На карте из 20 000 точек появилось 100 045 кластеров. Зафиксированы 28 разных кодов, включая три предъявления с пустым ответом. Из обучающих окон выбраны все девять с пятью буквами, допускающими перестановку. Для каждого окна сравниваются ответы до и после дальнейшего обучения, затем при неизменной памяти меняется вход.

| Условие | Точное совпадение | Средний Жаккар | Различающихся битов из 100, в среднем |
|---|---:|---:|---:|
| Повтор после обучения | 9/9 | 1,000 | 0 |
| Сдвиг позиций на 3 | 9/9 | 1,000 | 0 |
| Замена одной буквы | 0/9 | 0,207 | 14,22 |
| Перестановка букв | 0/9 | 0,114 | 15,78 |
| Незнакомое окно | 0/9 | 0,031 | 22,67 |

Во всех пяти условиях получено по девять разных непустых кодов. Кольцевой сдвиг переставляет десять интерпретаций. При единственном максимуме выбранный вход поэтому сохраняется. Это проверка механизма выбора контекста на одной карте и перекрывающихся окнах. [Сводка](results/n1/seed-42/evaluation.json) · [Парные ответы](results/n1/seed-42/pairs.json) · [Рост памяти](results/n1/seed-42/training.json).

## N2.1–N2.5 · прогноз по активации и молчанию кластера

Клетка оценивает частоту будущей единицы отдельно для двух состояний каждой маски. После получения исхода она сравнивает ошибку условного прогноза с ошибкой фона. Для ответа `gain` выбирается кластер с наибольшим положительным выигрышем с поправкой на число наблюдений. [Выбор по пилоту](docs/readout_selection.md) зафиксирован перед независимой серией.

![Прогноз после активации одного и двух входов, ошибки на шуме и редких событиях](results/n2-readout-confirm/effect.svg)

Для пересчёта интервалов и проверки всех опубликованных таблиц N2.1–N2.5 выполните `python -m tools.verify_readout`. Для полного повтора используйте новые каталоги. Число рабочих процессов задаёт параметр `--workers`. ZIP с корпусом для этой серии не требуется.

```bash
python -m ant.n2.ablation --out artifacts/ablation
python -m ant.n2.readout_experiment pilot --out artifacts/readout-pilot --workers 2
python -m ant.n2.readout_analysis pilot artifacts/readout-pilot --pilot artifacts/readout-pilot --write
python -m ant.n2.readout_fields --selection artifacts/readout-pilot/selection.json --out artifacts/readout-fields --workers 2
python -m ant.n2.rare_probe artifacts/readout-fields --out artifacts/readout-fields/rare.csv --workers 2
python -m ant.n2.readout_experiment confirm --selection artifacts/readout-pilot/selection.json --out artifacts/readout-confirm --workers 2
python -m ant.n2.readout_analysis confirm artifacts/readout-confirm --pilot artifacts/readout-pilot --write
python -m tools.verify_readout --compare artifacts/readout-confirm
```

График строится командой `python -m tools.plot_readout results/n2-readout-confirm artifacts/readout.svg` с дополнительной библиотекой Matplotlib.

## Исходный N2 · ответ активного кластера

[Первый протокол](docs/n2_protocol.md) и [разбор отрицательного результата](docs/n2_results.md) сохранены для сравнения с новыми правилами.

Пилот и подтверждающая серия используют отдельные диапазоны seed. Для повторения выполните команды из корня проекта. Исходный ZIP для N2 не требуется.

```bash
python -m ant.n2.experiment --config configs/n2-pilot.json --out artifacts/n2-pilot
python -m ant.n2.experiment --config configs/n2-confirm.json --out artifacts/n2-confirm
python -m ant.n2.diagnose results/n2-confirm artifacts/n2-diagnostics.csv
```

Последняя команда проверяет комплектность окон, хеш конфигурации и парные интервалы. Затем повторяет чистые потоки до конца фазы B и сверяет ошибки клетки, частоты и замороженной копии с опубликованными значениями. Для сравнения доступны [индивидуальные разности](results/n2-confirm/summary.json) и [диагностика по seed](results/n2-confirm/diagnostics.csv).

## Раздел 9 · локальные квоты и общая память

В [отдельном опыте](docs/memory_protocol.md) четыре правила размещения получают одну и ту же последовательность входов и предложений. На фиксированной карте с 16 входами в 30 парных потоках зарегистрировано 3 825 редких событий. При общем запрете дубликатов Brier на этих тактах составил 0,3183 с локальными квотами и 0,5209 при общем пуле. На всей фазе B разница меньше, 0,1001 и 0,1030 соответственно. [Результаты и ограничения](docs/memory_results.md).

![Квоты памяти и точность на редких событиях](results/memory/effect.svg)

Первая команда проверяет опубликованные таблицы. Вторая проводит опыт заново на 30 seed, третья сверяет все 240 потоков и 960 строк результатов.

```bash
python -m tools.verify_memory results/memory
python -m ant.n2.memory_experiment --config configs/memory.json --out artifacts/memory --workers 2
python -m tools.verify_memory results/memory --compare artifacts/memory
```

График можно повторить с Matplotlib командой `python -m tools.plot_memory results/memory artifacts/effect.svg`.

## Структура комплекта

| Файлы | Назначение |
|---|---|
| ant/legacy/core.py, space.py, hebb.py | Маски и счётчики, фильтрация, консолидация, снимки состояния и чтение без обучения |
| ant/legacy/text.py, ant/audit.py | Ввод, раскладка по позициям, сдвиг, чтение исходного ZIP |
| ant/demo.py и ant/pilot.py | Ручной пример и опыт на тексте |
| ant/legacy/unsupervised.py и ant/n1.py | Профили N1, выбор контекста и парные пробы |
| ant/n2/ | Клетка с задержанной проверкой, контроли, диагностика и сравнение правил памяти |
| ant/n3/ | Подрезка рецепторов, консолидация, забывание и проверка возврата к A |
| ant/n4/ | Обмен импульсами, локальные поля, пробы памяти и оценка вклада групп |
| ant/n5/ | Два канала, приоритеты отправителей и проверка самостоятельного разделения функций |
| tools/verify.py, tools/report.html.in | Повторная оценка сохранённых ответов и построение отчёта |
| tools/vb_parity.py и файлы *.vb.txt | Подготовка отдельной проверки идентичности |
| tests/ | Автономные тесты Python и дополнительный числовой пример на C |
| docs/ | [Соответствие методов](docs/source_mapping.md) и [журнал решений](docs/decisions.md) |
| results/lecture/seed-42 и results/pilot/seed-* | Книги, карты, параметры, версии, контрольные ответы, счётчики обучения и сводки |

В опытах N0 в metrics.csv записаны ответы обучающего потока. В summary.json — проверки на отдельном отрезке без обновления памяти. Эти числа относятся к разным выборкам. Нулевой FP в итоговой проверке не означает, что ошибок на обучающем потоке не было. В названии lecture обозначены выбранные по лекции контрольные шаги. Все значения получены в этом проекте на Python.

Готовые исполняемые файлы, корпус и проект VB из оригинального архива в этот комплект не включены.

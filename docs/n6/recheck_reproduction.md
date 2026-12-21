# ANT N6.7 · воспроизведение повторной проверки

[Отчёт](recheck_results.md) · [Протокол](recheck_protocol.md) · [Исходный разбор](../../research/n6/n66_probes/ANT_N66_REVIEW.md) · [Код эксперимента](../../ant/n67)

Все команды выполняются из корня Git-копии ANT. Достаточно стандартной библиотеки Python, для приложения нужны включённые assert. Использованы CPython 3.12.14 на Windows и 3.14.4 на Linux. Результаты, входящие в присланное приложение, получены автором на 3.12.16. Число workers можно уменьшить. Для каждой новой генерации указать свободный путь.

## Проверка без повторного обучения всех сетей

```bash
python -B -m unittest discover -s tests -v
python -B -m tools.verify_n66
python -B -m tools.n66_halves verify
python -B -m tools.verify_n67
python -B -m tools.n67_diagnostics verify
python -B -m tools.n67_figure verify
```

На обеих машинах прошёл 231 тест ANT. Верификаторы отдельно исполнили 11 тестов предыдущего приложения и 12 тестов нового. В этой серии код legacy не менялся, отдельного сопоставления с VB не проводили.

Команда tools.verify_n67 проверяет 18 файлов присланного приложения, пилотные сводки и примеры частот, бюджет, параметры, контрольные суммы, полноту пар и повторный анализ таблицы N6.7. Помимо пересчёта сводки все три обязательные разности и все 80 защитных условий отдельно проверяются прежней функцией интервалов N6. Вариант с `--pilot-only` выполняет только часть с приложением. Последние две команды проверяют добавленный после получения результатов разбор и рисунок.

## Приложение N6.6

Архив ANT_N66_PROBES.zip оставлен вне Git. Его SHA-256 — `6eafb6bb2cbbf52e6d6119f6b88b89e56bc894b9331dac5e280a4b3442839cbc`. Отдельная записка совпала с вложенной побайтно. [Распакованные материалы](../../research/n6/n66_probes) сохранены в исходном виде. Базовая версия ANT — [da1c54c](https://github.com/ViktorPoyarkov/ant/commit/da1c54ccd7868a7102d78a9b8ccff732c6f58c70).

```bash
python -B research/n6/n66_probes/generate.py artifacts/n66-cache-v1 --workers 6
python -B research/n6/n66_probes/probe.py artifacts/n66-cache-v1 artifacts/n66-probes-v1 --workers 6
python -B research/n6/n66_probes/analyze.py artifacts/n66-probes-v1
python -B research/n6/n66_probes/rates.py artifacts/n66-probes-v1 --cache artifacts/n66-cache-v1 --workers 6
python -B research/n6/n66_probes/freeze.py artifacts/n66-probes-v1 --cache artifacts/n66-cache-v1 --workers 6
python -B -m tools.verify_n67 --pilot-only --probes artifacts/n66-probes-v1
```

На обеих машинах восстановлены 384 строки check, 4608 pilot, 2688 rates, 384 freeze и четыре сводки JSON. В том числе повторно сверены 96 записей по восьми показателям N6.6. В приложении используются номера 120000–120007 и 130000–130047.

На Linux все восемь файлов совпали побайтно. Для такой проверки выполнить `python -B research/n6/n66_probes/check.py artifacts/n66-probes-v1`. На Windows отличались последние разряды чисел в CSV freeze, pilot и rates, соответственно 1, 19 и 8 значений с максимальной разностью около 1,11 × 10⁻¹⁶. В JSON rates и summary отличались 5 и 32 значения с максимальной разностью менее 9 × 10⁻¹⁹. Сравнение в tools.verify_n67 допускает абсолютное отклонение 10⁻¹², метки сверяются точно.

## Независимый пилот и подтверждение N6.7

[Пилот](recheck_pilot.md) выделен до расчёта подтверждения. Шестнадцать сетей 135000–135015 использованы только для выбора вероятности thin. Для проверки в отдельном файле выполнить следующие команды.

```bash
python -B -m tools.n67_pilot artifacts/n67-pilot-v1.json --workers 6
python -B -c "from ant.n4.common import compare; from ant.n2.readout_experiment import read; compare(read('artifacts/n67-pilot-v1.json'), read('configs/n6/recheck-pilot.json'))"
python -B -m tools.n67_rates verify
```

[Версия b5a6018](https://github.com/ViktorPoyarkov/ant/commit/b5a60180b0f684be0508ed681e2627d7931039b3) фиксирует код, конфигурацию, критерии и результат пилота до запуска на 140000–140255. Независимые прогоны Windows и Linux используют одни и те же 256 номеров. Повтор на второй машине проверяет воспроизводимость, объём выборки сохраняется. Состояние на клетку по методике ANT занимает 7754 байта для levels, 8042 для prefix_half и 8154 для варианта с частотами при пределе 8192. Ленты генератора и параллельные копии для сравнения находятся вне бюджета.

```bash
python -B -m ant.n67.experiment run artifacts/n6-recheck-v1 --workers 6
python -B -m tools.verify_n67 --compare artifacts/n6-recheck-v1 --probes artifacts/n66-probes-v1
python -B -m tools.n67_diagnostics verify --input artifacts/n6-recheck-v1
python -B -m tools.n67_figure verify
```

Если приложение запускать заново не требуется, опустить аргумент `--probes artifacts/n66-probes-v1`. Для автономного пересчёта своей сводки доступна команда `python -B -m ant.n67.experiment verify artifacts/n6-recheck-v1`. После прерывания и выхода прежнего процесса повторить команду run с флагом `--resume`. В каталоге seeds сохраняется атомарная контрольная точка на каждый номер. Повторное использование проверяет код, параметры и суммы. Появление complete.json означает завершение расчёта.

## Публикация

[Конфигурация](../../results/n6/recheck/config.json) · [Манифест](../../results/n6/recheck/manifest.json) · [Контрольные суммы](../../results/n6/recheck/complete.json) · [CSV](../../results/n6/recheck/metrics.csv) · [Сводка](../../results/n6/recheck/summary.json) · [Частоты](../../results/n6/recheck_rates.json) · [Дополнительный разбор](../../results/n6/recheck_diagnostics.json) · [Рисунок](../../results/n6/recheck_intervals.svg)

- Ключ строки — seed, case, model. На номер приходится 10 сценариев × 5 отправителей × 2 приёмника и ещё 8 строк для дополнительных приёмников в mixed ABA. Всего 27 648 строк. Контрольные суммы совпали на двух системах. На сервере файлы metrics.csv и summary.json совпали побайтно с версией из Git.
- Хеши tape, inputs, cues относятся к генератору, траекториям и собственным признакам. Messages охватывает выходы всех 16 клеток, wires — входы четырёх приёмников с калибровкой. При сравнении приёмников на одинаковой передаче сверяются также все счётчики отправителя.
- Поля e0 и e1 описывают первую перестановку и возврат. Далее идут пары по источникам до e7. Start — такт от нуля. N и absent — числа наблюдений с истинным AC и без него. Positive и negative — условные Brier на этих тактах. Time и reached — время с ограничением в 1024 такта и признак достижения критерия восстановления. Для отсутствующего события поля пустые.
- В summary раздел effects показывает преимущество repeat над указанным контролем для позднего периода в двух ветвях приёмника. В guards знак противоположный, положительные числа означают ущерб. В обоих случаях wins считает строго положительные разности. Отдельные waiting, waiting_first, freeze_gain и readers определены в [анализе](../../ant/n67/analysis.py). В дополнительном разборе интервалы delay_gate и repeat_delay относятся к разности первого и второго указанных методов.

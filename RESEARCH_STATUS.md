# ANT · N7 · оценка образа и срок памяти

[Отчёт N7.0](research/n7/pilot/ANT_N7_REPORT.md) · [Лаборатория](research/n7/pilot/ANT_N7_LAB.html) · [Пилот](research/n7/pilot/README.md) · [База N6.8](docs/n6/selective_results.md).

## Сессия N7 завершена

[Отчёт N7.1](docs/n7/retention_results.md) · [Протокол](docs/n7/retention_protocol.md) · [Интерактивная лаборатория](results/n7/retention_lab.html) · [График решений](results/n7/retention_intervals.svg) · [Данные](results/n7/retention-confirm) · [Разбор пропусков](results/n7/opportunity.json) · [Как повторить](docs/n7/retention_reproduction.md)

Поставка ecaee3b. На Windows и Linux воспроизведены все пять серий N7.0. В N7.1 параметры зафиксированы в e4e16b2, расчёт обеих выборок выполнен на 74a0449. Совпали все десять файлов двух запусков. Дополнительная проверка по таблице подтвердила 13 решений. На каждой машине прошли 263 теста ANT и 28 отдельных тестов пилота. В Chrome на Windows проверены 72 сочетания ширины, фазы и контроля.

Выполнены 5 из 13 условий N7.1. По сравнению с фиксированным сроком 40 среднее отклонение снизилось на 2,68%, но прежняя реакция сохранялась на 25,625 эпизода дольше. При равных квотах преимущество общей оценки не установлено. Для термостата сохраняем базу fixed. Для N6.8 остаётся gate с prefix_half. N7.2 описана в отчёте как предложение и не запускалась.

Журналы и контрольные точки в artifacts/n70-replay-v1, artifacts/n71-dev-v1 и artifacts/n71-confirm-v1. Серии завершены. Проверять через `python -B -m tools.verify_n71 --compare artifacts`, `python -B -m tools.n71_figures --check` и `python -B -m tools.n70_replay verify artifacts/n70-replay-v1`.

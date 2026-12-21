# ANT · N6.7 · проверка правила на следующем отрезке

[Разбор N6.6](research/n6/n66_probes/ANT_N66_REVIEW.md) · [Приложение](research/n6/n66_probes/README.md) · [База da1c54c](docs/n6/prefix_results.md).

## Серия завершена

[Результаты](docs/n6/recheck_results.md) · [Рисунок](results/n6/recheck_intervals.svg) · [Протокол](docs/n6/recheck_protocol.md) · [Воспроизведение](docs/n6/recheck_reproduction.md) · [Сводка](results/n6/recheck/summary.json).

В mixed ABA на 256 сетях повторная проверка снизила позднюю ошибку на 2,35%. Пройдены три основных сравнения и 33 из 80 защитных условий. Общий критерий не выполнен. Действующий ориентир — gate 64/4/0 с prefix_half. Вторая перестановка ухудшает прогноз истинных AC при repeat. В balanced есть ущерб даже на постоянных входных связях.

Пилот 135000–135015. Подтверждение 140000–140255. [Фиксация до запуска](https://github.com/ViktorPoyarkov/ant/commit/b5a6018) · [27 648 строк](https://github.com/ViktorPoyarkov/ant/commit/105635f) · [Разбор после получения данных](https://github.com/ViktorPoyarkov/ant/commit/a95e74e). Приложение N6.6 заново рассчитано в artifacts/n66-cache-v1 и artifacts/n66-probes-v1. На Windows и Linux серия в artifacts/n6-recheck-v1 завершена. Подтверждено совпадение таблицы и сводки. На обеих системах прошёл 231 тест ANT, отдельно 12 тестов приложения. Повторный запуск и ожидание не требуются.

Предложение N6.8 описано в конце отчёта. Прежде чем выбирать новое правило, стоит проверить решения об отклонении кандидатов на одинаковой будущей ленте. Новая подтверждающая серия не начата.

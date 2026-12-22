# ANT · N7 · оценка образа и срок памяти

[Отчёт N7.0](research/n7/pilot/ANT_N7_REPORT.md) · [Лаборатория](research/n7/pilot/ANT_N7_LAB.html) · [Пилот](research/n7/pilot/README.md) · [База N6.8](docs/n6/selective_results.md).

## Сессия N7.2 завершена

[Итоги](docs/n7/separation_results.md) · [Лаборатория](results/n7/separation_lab.html) · [График](results/n7/separation.svg) · [16 решений](docs/n7/separation_decisions.md) · [Протокол](docs/n7/separation_protocol.md) · [Данные](results/n7/separation-confirm) · [Воспроизведение](docs/n7/separation_reproduction.md)

[Дополнение N7.1](research/n7/diagnostics/ANT_N71_REVIEW.md) воспроизведено на обеих машинах, совпали 3 файла и 8192 проверяемых значения. [Исходная работа N7.1](docs/n7/retention_results.md) сохранена.

В N7.2 план 781c573, расчёты 9729728. Подтверждение на 256 новых сетях, общая первая фаза и шесть продолжений, 14 336 строк. Совпали все десять файлов отладки и подтверждения на Windows и Linux. По 275 тестов проекта и 6 тестов дополнения прошли на каждой машине. Независимо сверены 16 решений и [дополнительный разбор ошибок](results/n7/separation_errors.json).

Выполнены 8 из 16 условий. Сохранение по физическим повторам выросло с 55,44% до 80,73%, при случайном отборе 90,17%. При постоянной отмене резко возросли ошибки на обычных образах. База термостата остаётся fixed с выбором по знаку, для N6.8 сохраняется gate с prefix_half. Следующий вопрос о месте отмены предложен в отчёте как N7.3 и не запускался.

Работа завершена. Для сверки готовых файлов используйте `python -B -m tools.verify_n72 --compare artifacts` и `python -B -m tools.n72_figures --check`. Журналы в artifacts с именами n71-review-v1, n72-dev-v1, n72-confirm-v1, n72-checks-v1, n72-errors-v1 и n72-tests-v1 с расширением .log.

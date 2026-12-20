# ANT · N6.4 · число источников сигнала

[Разбор N6.3](research/n6/n63_probes/ANT_N63_REVIEW.md) · [Приложение](research/n6/n63_probes/README.md) · [База ebcf2ed](docs/n6/guard_results.md) · [Протокол](docs/n6/field_protocol.md).

## Реализация N6.4 зафиксирована в bc53e72

Сервер выполняет полный повтор 13 таблиц приложения под artifacts/n63-probes-v1. Журнал artifacts/n63-probes-v1.log, начальный PID 314765. На Windows два файла ключевой репликации 95000–95063 совпали побайтно. Все 33 хеша и 11 тестов приложения, также 7 новых тестов, прошли на обеих машинах.

Основной запуск N6.4 на 256 сетях начат на Windows в artifacts/n6-field-confirm-v1, а сетевой на 32 — на Linux в artifacts/n6-field-network-v1, журнал с тем же именем и расширением .log. Для каждой серии сверять журналы, счётчики и complete.json до повторного запуска. Не создавать повторную копию в том же каталоге. При прерывании команда python -m ant.n64.experiment confirm run artifacts/n6-field-confirm-v1 --workers 6 --resume, аналогично network. После завершения провести перекрёстный повтор на второй машине и сверить хеши итогов.

Сохранить в results/n6/field-confirm и field-network только config.json, manifest.json, complete.json, metrics.csv и summary.json после сверки. Затем проверить полные тесты и tools.verify_n64 --compare artifacts, измерить производительность tools.n64_benchmark, подготовить отчёт и инструкции. Синхронизировать с GitHub и сервером. Прежние решения N6 не менять. Завершив задачу, остановить автовозобновление N6.4.

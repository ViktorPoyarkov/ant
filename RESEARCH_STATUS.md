# ANT · N7 · оценка образа и срок памяти

[Отчёт N7.0](research/n7/pilot/ANT_N7_REPORT.md) · [Лаборатория](research/n7/pilot/ANT_N7_LAB.html) · [Пилот](research/n7/pilot/README.md) · [База N6.8](docs/n6/selective_results.md).

## N7.1 · подтверждение закончено

[Протокол](docs/n7/retention_protocol.md) e4e16b2. Код 74a0449. Оба прогона завершены и проверены на Windows и Linux в artifacts/n71-dev-v1 и artifacts/n71-confirm-v1, запускать снова не нужно. Совпали SHA-256 всех десяти файлов. Исходный пилот ecaee3b повторён в artifacts/n70-replay-v1 на обеих машинах.

Итог 5 из 13. Сохраняем фиксированный срок. Опубликованы [данные](results/n7/retention-confirm/summary.json) и [поясняющий разбор](results/n7/opportunity.json). Завершить проверку `python -m tools.verify_n71 --compare artifacts`, все тесты, лабораторию и документацию, сверить GitHub и сервер и снять автоматизацию сессии N7.

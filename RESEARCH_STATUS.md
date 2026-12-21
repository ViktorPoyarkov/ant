# ANT · N6.5 · память о локальном входе

[Разбор N6.4](research/n6/n64_probes/ANT_N64_REVIEW.md) · [Приложение](research/n6/n64_probes/README.md) · [База f245eec](docs/n6/field_results.md).

## Две независимые сборки результатов

[Протокол](docs/n6/port_protocol.md). Все девять результатов приложения сверены на Windows и Linux. 12 тестов N6.5 прошли на исторических данных. Код измерений в ant/n65 зафиксирован до новых данных. Порядок на Windows — confirm, network. На Linux — network, confirm. Оба складывают журналы в artifacts/n6-port-{stage}-v1.log, контрольные точки и результаты в artifacts/n6-port-{stage}-v1. Проверить процессы и complete.json перед возобновлением через python -m ant.n65.experiment STAGE run DIR --resume --workers 6. После получения обеих серий сравнить на двух машинах, проверить тесты, опубликовать сводки и раздельные решения, синхронизировать Git и остановить задачу N6.5.

# ANT · N6.8 · ранняя замена и повторные победы

[Разбор N6.7](research/n6/n67_probes/ANT_N67_REVIEW.md) · [Приложение](research/n6/n67_probes/README.md) · [База 77a5134](docs/n6/recheck_results.md).

## Независимый расчёт запущен на Windows и Linux

[Протокол c00d0be](https://github.com/ViktorPoyarkov/ant/commit/c00d0be3f33650888dac52c1d4bb1c8e6bf4da6f) · [Условия](docs/n6/selective_protocol.md) · [Выбор ER](docs/n6/selective_pilot.md) · [Диагностика](docs/n6/selective_diagnostics.md). Воспроизведены архив N6.7 с нуля и пилот с 24 сетями. 4032 истории, 16 пересчётов prefix_half, предыдущие интервалы проверены на обеих машинах. Журналы artifacts/n67-probes-v1.log, n68-pilot-v1.log и n68-replay-v1.log. Опыт с ценами ошибок на исторических лентах в artifacts/n68-costs-v1 и results/n6/selective-costs. Файлы совпали побайтно.

Основная серия 160000–160255 в artifacts/n6-selective-v1, журнал artifacts/n6-selective-v1.log. Проверить процесс, число записей в seeds и complete.json до любого повторного запуска. При остановке только после выхода старого процесса продолжить через python -B -m ant.n68.experiment run artifacts/n6-selective-v1 --workers 7 --resume. Не менять код в ant или условия после старта. Отдельная проверка ролей на 140000–140031 в artifacts/n68-roles-v1. Полные тесты в artifacts/n68-check-v1.log. Ранее уже запущенные расчёты не дублировать.

После завершения сравнить контрольные суммы обеих машин. В results/n6/selective-roles сохранить metrics.csv, decisions.csv и summary.json. Вызвать tools.verify_n68.audit для полного каталога подтверждения и поместить только config.json, manifest.json, metrics.csv, summary.json, complete.json в results/n6/selective. Запустить python -B -m tools.n68_context write и python -B -m tools.n68_figure write. Проверить обе машины через tools.verify_n68 --compare artifacts/n6-selective-v1 --probes artifacts/n67-probes-v1 --cache artifacts/n67-cache-v1, tools.n68_context verify, tools.n68_figure verify, tools.n68_roles verify и tools.n68_costs verify. Написать отчёт и воспроизведение в docs/n6, обновить README и этот файл, сверить GitHub и сервер. После завершения снять автоматизацию N6.8.

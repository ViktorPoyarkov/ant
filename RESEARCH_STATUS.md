# ANT · N6.7 · проверка правила на следующем отрезке

[Разбор N6.6](research/n6/n66_probes/ANT_N66_REVIEW.md) · [Приложение](research/n6/n66_probes/README.md) · [База da1c54c](docs/n6/prefix_results.md).

## Основной расчёт запущен на Windows и Linux

[Протокол](docs/n6/recheck_protocol.md) · [Параметры](configs/n6/recheck.json) · [Фиксация до данных](https://github.com/ViktorPoyarkov/ant/commit/b5a6018). На 16 отдельных номерах 135000–135015 получено 526/2704 для прореживания. Приложение N6.6 воспроизведено с обучения на двух машинах в artifacts/n66-cache-v1 и artifacts/n66-probes-v1. Linux совпал побайтно. Архив SHA-256 6eafb6bb2cbbf52e6d6119f6b88b89e56bc894b9331dac5e280a4b3442839cbc.

Серия 140000–140255 на обеих машинах в artifacts/n6-recheck-v1, журналы artifacts/n6-recheck-v1.log. Проверить процессы и complete.json перед повторным запуском. Только после сбоя и выхода процесса продолжать через python -B -m ant.n67.experiment run artifacts/n6-recheck-v1 --workers 6 --resume. Журналы тестов artifacts/n6-recheck-regression-v1.log. Диагностика частот готова в tools/n67_rates.py и results/n6/recheck_rates.json.

После завершения сравнить complete.json, вызвать tools.verify_n67.audit на полном каталоге, скопировать в results/n6/recheck только пять файлов config.json, manifest.json, complete.json, metrics.csv и summary.json. На обеих машинах запустить python -B -m tools.verify_n67 --compare artifacts/n6-recheck-v1 --probes artifacts/n66-probes-v1. Написать отчёт и воспроизведение в docs/n6, обновить README и этот файл. Синхронизировать GitHub и сервер, отключить только автоматизацию N6.7.

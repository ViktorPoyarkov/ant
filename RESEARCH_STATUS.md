# ANT N7.3 · проверка первого объяснения

Исходная ревизия a5312f253c7cd33de102b35d2f13ca51336a8714. Работа по [заданию](research/n7/n73_brief/ANT_N73_RESEARCH_TASK.md), только R, A, B и C.

[Формулы](docs/n7/n73_protocol.md) · [Фиксация](docs/n7/n73_freeze.md). Модель 3625c28. Исторический архив повторился на Windows и Linux в artifacts/n73-bundle-replay-v1. Отладка v2 на Windows завершена, R сверена по исходным таблицам. В подтверждение допускается ровно диапазон 973031000–973031255 без изменения кода или порогов.

Основной запуск `python -Bu -m ant.n73.experiment run artifacts/n73-confirm-v1 --split confirm --workers 6` на обеих машинах на CPython 3.14.4. На Windows переносимый интерпретатор в artifacts/n73-cpython3144. Проверка `python -B -m ant.n73.experiment verify artifacts/n73-confirm-v1 --split confirm`. Для восстановления после остановки проверить процесс и наличие complete.json. Добавлять --resume только для незавершённого расчёта. Анализ `python -B -m tools.n73_analyze artifacts/n73-confirm-v1 artifacts/n73-confirm-analysis-v1 --split confirm`. Если анализ уже завершён, не дублировать. Закончить проверки отладки и переноса v2 на сервере, сверить результаты, тесты, рисунки и отчёт, синхронизировать GitHub и сервер и удалить автоматизацию a7d86c33-f4e2-47c9-8d8b-1d3ab39e2294.

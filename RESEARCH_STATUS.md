# ANT · N7 · оценка образа и срок памяти

[Отчёт N7.0](research/n7/pilot/ANT_N7_REPORT.md) · [Лаборатория](research/n7/pilot/ANT_N7_LAB.html) · [Пилот](research/n7/pilot/README.md) · [База N6.8](docs/n6/selective_results.md).

## Новая сессия N7.2 · разделение памяти и решения

База 355f126. [Диагностика N7.1](research/n7/diagnostics/ANT_N71_REVIEW.md) из 4697b1e полностью повторена на обеих машинах в artifacts/n71-review-v1. Сверены три файла, 1024 строки и 8192 поля. [Протокол](docs/n7/separation_protocol.md) 781c573 зафиксирован до разработки. Не менять после старта подтверждения.

Запуски `python -Bu -m ant.n72.experiment run artifacts/n72-dev-v1 --stage dev --workers 6`, потом на том же коде `python -Bu -m ant.n72.experiment run artifacts/n72-confirm-v1 --workers 6` на обеих машинах. Журналы совпадают с именами папок с добавлением .log. Для незавершённой серии без активного процесса использовать --resume. При наличии complete.json проверять через verify. После запуска сверить пять прежних вариантов с N7.1 на 16 отладочных сетях, все файлы Windows и Linux, независимо пересчитать 16 решений, опубликовать отчёт, данные и воспроизведение, выполнить полные тесты, синхронизировать GitHub и сервер, снять автоматизацию N7.2.

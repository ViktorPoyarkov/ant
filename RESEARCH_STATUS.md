# ANT N7.4 · подтверждение tri

[Задание](research/n7/n74_brief/ANT_N74_RESEARCH_TASK.md) · [Протокол](docs/n7/n74_protocol.md) · [Фиксация](docs/n7/n74_freeze.md) · [13 критериев](research/n7/n74_brief/proposal.json). База ea5c58d. R0 полностью совпала на Windows и Linux в artifacts/n74-r0-v2.log. Разработка v2 сверена с 76 800 исходными пробами N7.3, 34 656 группами пилота и локальным эталоном. Модель e597970.

Подтверждение в artifacts/n74-confirm-v1, анализ artifacts/n74-confirm-analysis-v1, журнал artifacts/n74-confirm-v1.log. CPython 3.14.4 на обеих машинах, на Windows artifacts/n73-cpython3144. Команда `python -Bu -m ant.n74.experiment run artifacts/n74-confirm-v1 --split confirm --workers 6`, для незавершённого вызова использовать --resume только после проверки процессов, без повторения готовых номеров. При complete.json переходить к verify --states и `python -B -m tools.n74_audit artifacts/n74-confirm-v1 --split confirm --oracle-workers 2`. Далее tools.n74_analyze, tools.n74_examples и tools.n74_signature.

По завершении сверить 13 критериев, подписи, два примера, четыре траектории, на обеих машинах тесты. Сохранить полные сырые данные и снимки в artifacts на обеих машинах, сводки и подписи в GitHub. Синхронизировать итоговый коммит, удалить автоматизацию a9c0a092-fb0c-4af2-818e-54c9dc6a6493 и закончить сессию.

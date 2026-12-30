# N7.15 · воспроизведение

Из исходного пакета нужны архив, `START_HERE.md` и `SHA256SUMS`. Архив содержит пилот и оценщик. Порт генератора независимой серии находится в `ant/n715`. Он сохраняет те же целочисленное ядро, обучающее правило, ленты, вмешательства и оценку.

SHA-256 архивного файла `ANT_N715_FULL.tar.gz`

`0b8f7f721049be66ae1d775f949d305cdaf7431683a074b4b8ef410e9dc591ca`

## Пилот

На обеих площадках распакуйте архив в `artifacts/n715-bundle` с удалением одного верхнего уровня каталога. Среда выполнения использует CPython 3.12, NumPy 2.3.5 и компилятор C++17, доступный как `g++` или `clang++`. В исходном комплекте проверка с флагом `--replay` также запускает обе независимые реализации.

```bash
cd artifacts/n715-bundle
python -B verify.py --hashes-only
python -Bu verify.py --replay --workers 4
python -B behavior.py data --world storm_repair --window 128
cd ../..
python -B -m unittest discover -s tests -q
python -B -m unittest -q ant.n715.test_n715
python -Bu -m ant.n715.run generate dev artifacts/n715-dev-v1 --workers 4
python -B -m ant.n715.run compare-pilot artifacts/n715-dev-v1 artifacts/n715-bundle artifacts/n714-dev-v1
```

Проверка порта использует полный пилотный комплект из `artifacts/n715-bundle`. Другой путь можно задать переменной среды `ANT_N715_TEST_BUNDLE`. Два файла контрольных траекторий должны совпасть с рабочими таблицами N7.14 `artifacts/n714-dev-v1/results/anchors.csv` и `artifacts/n714-dev-v1/results/static.csv`.

## Независимая серия

Начинайте с зарегистрированной ревизии. Генератор сверяет состояние рабочего дерева и протокол с регистрацией в коммите. Для каждой сети сначала записываются две матрицы и две группы ранних назначений, затем развилки до горизонта 64, переключения, фазы и пересадки памяти. Независимый Python повторяет `rise`, `quiet` и `free_only`. Готовая сеть отмечается контрольной точкой. После прерывания та же команда с тем же каталогом продолжит работу по оставшимся номерам. Запускайте одну команду генерации на каталог.

```bash
python -Bu -m ant.n715.run generate confirm artifacts/n715-confirm-v1 --workers 6
python -Bu -m tools.n715_evidence score confirm artifacts/n715-confirm-v1 artifacts/n715-confirm-analysis-v1
python -Bu -m tools.n715_evidence audit confirm artifacts/n715-confirm-v1 artifacts/n715-audit.json --workers 4
```

В `tapes/<seed>.bin.gz` по одной ленте для каждой из 21 среды в порядке `quiet.ALL`. Каждый эпизод занимает 57 байт. В `journals/<seed>.bin.gz` последовательно хранятся журналы 252 и 294 траекторий. Порядок совпадает со строками `trace.csv.gz` и `quiet_trace.csv.gz` для этого номера. В записях по 24 байта находятся выборы, оплаты, прогноз и управляющие флаги. Поля `states` хранят SHA-256 последовательностей из 32 восстановленных снимков по 1 984 байта. Десять агрегированных входов оценщика находятся в `data`. Результаты повторного расчёта решений на копии этих файлов и описательные таблицы находятся в каталоге анализа.

Архивные таблицы сравниваются по SHA-256 после распаковки. При расхождении команда `compare-pilot` указывает первый отличный ряд. Для двух независимых каталогов используйте `python -B -m tools.n715_evidence compare <windows-wsl> <ubuntu> <manifest>`. Сравнение включает все десять входов оценщика, два независимых пересчёта и контрольные суммы двоичных лент и журналов по сетям.

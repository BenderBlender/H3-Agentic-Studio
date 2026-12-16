# H3 Distance Attention · Tela

В [штатном workflow v9](../../docs/OPEN_H3_REGENERATE.md) Distance Attention по умолчанию выключен. Чтобы включить [вариант B](../../Monociclo_Compare/Distance_Faces/REPORT.html), поставьте галочку в Studio или передайте `--draft-distance-attention`. Встроенная библиотека `bin/h3_distance.dll` совпадает с проверенной сборкой для локальной RTX 4090. Вариант B действует на первых двух шагах Turbo-черновика, второй проход идёт без патча. Экспериментальный запуск ниже использует отдельные библиотеки `work/distance_attention/bin` и собственные флаги обоих этапов. ComfyUI не запускается.

[Сравнения и выводы](../../Monociclo_Compare/Distance_Attention/REPORT.html) · [YCNodes](https://github.com/yichengup/ComfyUI-YCNodes-MiniMax-H3) · [Контракт двух проходов](../../docs/OPEN_H3_REGENERATE.md)

## Пресеты черновика в Tela и Studio

В [сравнении](../../Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Compare.html) выбраны № 10 с Dynamic CFG и № 09 с постоянным CFG 1. Для однооконных черновиков Turbo 8step оба режима используют одну и ту же библиотеку. В установленной версии `bin/h3_draft_cfg.dll` совпадает с `work/dynamic_cfg_draft/h3_distance.dll`, SHA-256 `611c6bfe7b54d468135972225d3461eee37044598325e28472ca72624b0afccd`. Скрипт сборки ниже создаёт экспериментальные файлы отдельно. Для восстановления локальной установки скопируйте проверенный DLL в `bin/h3_draft_cfg.dll`. Проверяйте ABI 5 и хеши по результатам № 09 и № 10. Штатный запуск использует `tools/h3_generate_latent.py`.

## Сравнение Dynamic CFG на черновике

[Отчёт с четырьмя черновиками и замерами](../../Monociclo_Compare/Dynamic_CFG_Draft/REPORT.html) · [Сравнение лиц](../../Monociclo_Compare/Dynamic_CFG_Draft/faces.mp4) · [Полные кадры](../../Monociclo_Compare/Dynamic_CFG_Draft/full.mp4)

Для изолированной проверки используется непрерывный вызов семплера с обоими предсказаниями на каждом шаге. Сравнение запускается в одном временном окне без Prompt Relay. Сборка `python -B tools/distance_attention/build_cfg_draft.py` из x64 Native Tools создаёт файлы в `work/dynamic_cfg_draft`. Входом служит комплект `Monociclo_Compare/Dynamic_CFG_Draft/videos/00_control_B.regenerate` из workflow v7. Скрипт `cfg_draft.py` принимает `01_yc_default`, `02_constant_mean`, `03_draft_range` и защищает существующие результаты от перезаписи. Для повторов укажите новый JOB и перенесите туда контрольный комплект. В режиме № 09 и на втором проходе используется CFG 1.

### Ночная погоня

[Ночной отчёт](../../Monociclo_Compare/Dynamic_CFG_Night/REPORT.html) · [Контроль и YCNodes](../../Monociclo_Compare/Dynamic_CFG_Night/compare.mp4) · [YCNodes и постоянный CFG](../../Monociclo_Compare/Dynamic_CFG_Night/mean.mp4)

Для ночной серии `cfg_night.py` использует архивный контроль `Distance_Attention/videos/03_spark_early.regenerate` и все шесть референсов в порядке из манифеста. Готовая серия защищена от повторной записи. Для нового запуска задайте новую папку JOB в том же каталоге сравнения. Сначала запустите `python -B tools/distance_attention/cfg_night.py 01_yc_default 02_constant_mean`, затем `python -B tools/distance_attention/cfg_night_review.py`. Для формирования отчёта заполните `notes.json` по результатам просмотра и запустите `python -B tools/distance_attention/cfg_night_report.py`. Время диффузии берётся из журнала движка, длительность всего запуска включает подготовку и экспорт.

### Повтор без Distance Attention и полный прогон IC hf8

* [Сравнение шести черновиков](../../Monociclo_Compare/Dynamic_CFG_Night_Off/REPORT.html) использует исходный контроль `06_spark_control`. `cfg_clean.py` передаёт флаг `--no-draft-distance-attention` в ту же экспериментальную сборку и сохраняет новые результаты отдельно. Скрипт `cfg_clean_review.py` сверяет оба режима по каждой паре. Варианты `compare`, `stills` и `report` создают видео, выборки по `marks.json` и отчёт по наблюдениям из `notes.json`.
* `cfg_hf8.py` берёт из `Night_Sofia_2K_Comparison/07_ic_hf8_2k.json` ссылку на набор исходных материалов, проверяет оба промта и шесть изображений. Он запускает Turbo v4, Sigma Refiner, Distance Attention B и Dynamic CFG на первом проходе, затем штатный IC hf8 на свежем латенте с CFG 1. Скрипт `cfg_hf8_review.py` проверяет этапы в режимах `draft` и `final`, а в режиме `compare` формирует парные MP4. Для выборки из готовых роликов используйте `cfg_hf8_report.py stills`, для отчёта — `cfg_hf8_report.py`.

Все серии используют отдельные папки с защитой от перезаписи. Для повтора выберите свободную папку JOB. Сравнения относятся к конкретным сценам. В новых тестах меняйте только один параметр за раз.

## Применение на другой сцене

Из корня проекта в PowerShell. Пример берёт промт и упорядоченные референсы из сохранённого прогона Studio. Для другой сцены замените путь к промту и аргументы `--ref`. Для реального запуска удалите `--check` и выберите свободное имя MP4 в доступном для записи каталоге результатов.

```powershell
$py = '.\work\regenerate\python\python.exe'
$source = '.\Monociclo_Compare\Studio_HF8_AB\videos\01_turbo_v4_hf8.regenerate'
$manifest = Get-Content "$source\workflow.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$refs = foreach ($ref in $manifest.references) { '--ref'; "$source\inputs\$($ref.file)" }
& $py -B tools\distance_attention\workflow.py --check --distance-draft off --distance-ic early `
    --prompt-file "$source\inputs\prompt.txt" @refs --aspect 21:9 --frames 240 --seed 24107 `
    --models M:\Models --draft-lora-dir V:\Tela_Models\loras --output V:\Tela_Output\distance-ic.mp4
```

`--check` проверяет план и наличие файлов. Права на запись проверяйте отдельно. При работе скрипт запускает обычную последовательность Turbo v4 с Sigma Refiner → IC hf8, сохраняет MP4 первого прохода и его нативный латент. В манифесте лежат поля `distance` и `distance_ic`. Если нужен только первый проход, используйте `--draft-only` с `--distance-ic off`. Используется ручной потолок 75% и настройка автоматического ограничения Studio на момент старта.

| Ключ | Вариант | Spark | Масштаб / вес времени | Когда применяется |
|---|---|---|---|---|
| --distance-draft | off | штатный | — | контроль по умолчанию |
| --distance-draft | early | штатный | 15 / 2 | σ от 1 до 0,98 включительно |
| --distance-draft | dense | выкл. | — | контроль для readme и local |
| --distance-draft | readme | выкл. | 15 / 2 | σ от 4,5 до 0, все 7 шагов |
| --distance-draft | local | выкл. | 1 / 3 | σ от 2,5 до 0, все 7 шагов |
| --distance-ic | off | штатный | — | контроль по умолчанию |
| --distance-ic | early | штатный | 15 / 2 | σ от 1 до 0,99 включительно |

## Реализация

За основу взяты опубликованная таблица параметров YCNodes и локальная версия `py/H3DistanceAttentionPatcher.py` (коммит `efbe83f69ffa97a251a575ce42edc7bf8005da0c`). У них различаются начальные значения. Из локального кода перенесена формула штрафа перед softmax для пар токенов целевого видео.

```text
bias = -sqrt(dx² + dy² + (temporal_weight × dt)²) / receptive_field_scale
```

Размеры по времени и пространству берутся из текущей раскладки H3. Текст, звук и референсы стоят до целевого видео. Их пары напрямую не штрафуются. Изменение нормировки внимания и следующих слоёв может косвенно повлиять и на них. Штраф вычисляется внутри FP8 attention с учётом порядка ключей и основания экспоненты. Полная квадратная матрица отдельно не создаётся.

`TELA_H3_DISTANCE` состоит из четырёх чисел в порядке scale, temporal, start, end. Скрипт задаёт их отдельно для каждого процесса и очищает унаследованные значения. Для IC и черновика с обычным Spark доступны первые два плотных шага. Для агрегированных ключей разреженного внимания нет однозначной пространственной позиции. Выход на такой шаг с активной маской останавливает эксперимент с ошибкой. Поддерживается проверенный путь FP8 8×3 с динамическим ограничением нагрузки и без CUDA Graphs.

## Сборка и проверка

Используйте x64 Native Tools для VS 2022 с NVCC, текущим деревом `_build/tela-main`, совместимым объектным набором `_build/build-main-sm89` и файлами линковки `work/studio_thermal` от `tools/build_studio_thermal.py`. Сборщик формирует изменённые копии dense.cu и dit.cpp в рабочем каталоге. При смене версии исходников пересмотрите точки вставки. Не пересобирайте во время генерации.

```powershell
python -B tools\distance_attention\build.py
$py = '.\work\regenerate\python\python.exe'
& $py -B tools\distance_attention\verify.py
& $py -B tools\distance_attention\test_workflow.py
& $py -B tools\distance_attention\workflow.py --help
```

`verify.py` сопоставляет CUDA с прямым FP32-расчётом на выборке запросов, проверяет детерминизм и префикс. `test_workflow.py` подменяет процессы рендера и проверяет раздельное включение маски в 10 сочетаниях. `check_cuda.py` запускает малый пример для NVIDIA Compute Sanitizer. `run.py` воспроизводит фиксированные тесты из папки сравнения и блокирует повторную запись существующих результатов. Для нового сравнения выберите новый каталог STUDY и соответствующий JOB в compare.py. Исходные архивы сравнения должны оставаться доступными. `compare.py` проверяет MP4 и формирует синхронные сравнения для групп `0 1 2`, `6 3` и `4 5`.

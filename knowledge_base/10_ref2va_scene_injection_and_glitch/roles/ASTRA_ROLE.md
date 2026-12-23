# Роль Астры 6.3 / субагента — `10_ref2va_scene_injection_and_glitch`

1. Подготовить на `V:\` чистый `24 fps` / `121f` (`1024×576`, exact `16:9`) видео-референс (`-an`) и байтовые копии фото-референсов (без hardlink).
2. Прогнать замер статистики цвета (`luma_mean`, `std`, `HSV sat`, `R−B`) по `SRC` и `RAW`, а также покадровые `R/G/B` в конце ролика (`f72..end`), чтобы точно найти кадр начала «плоского» глитча H3.
3. При необходимости адаптировать параметры [`../reference_code/night_grade_and_glitch.py`](../reference_code/night_grade_and_glitch.py) (`--sat-keep`, `--cool-shift-b`, `--cool-shift-r`, `--glitch-start-frame`, `--pool-frames`, `--grain-sigma`) под освещение конкретной сцены (ночь, сумерки, неон, интерьер).
4. Проверить финальный `.mp4` (`ffprobe` + `4 fps` лист + `.wav`), убедиться, что `M:\...\knowledge_base\` не содержит `.mp4` и все временные файлы лежат в `V:\Tela_Cache\tmp\`.

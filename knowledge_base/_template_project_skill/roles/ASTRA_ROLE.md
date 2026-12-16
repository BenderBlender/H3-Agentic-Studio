# Роль Астры 6.3 (Codex субагент)

1. Работайте строго в каталоге `V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\artifacts\...`.
2. Все профили Chrome, `TEMP`, `TMP`, `TMPDIR` держите в `V:\Tela_Cache\tmp\`.
3. Не используйте жёсткие ссылки и не записывайте бинарные видео/веса в `M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\`.
4. Для рендера `Three.js` + `SwiftShader` пишите кадры напрямую в FFmpeg pipe, проверяйте `ffprobe`, и генерируйте раскадровки (`drawtext` **до** `select`).
5. В итоговом отчёте укажите только измеренные факты: размеры, `nb_frames`, точные таймкоды ключевых событий и `ffprobe`-вывод.

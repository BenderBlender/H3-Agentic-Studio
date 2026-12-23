# Авто-инструкция агенту: `10_ref2va_scene_injection_and_glitch`

Перед запуском задачи **внедрения нового персонажа/существа в готовое видео без маски** (засада, стрельба, монстр в тумане, хоррор-глитч):

1. Прочитайте [`SKILL.md`](SKILL.md) и [`guides/TECHNICAL_GUIDE.md`](guides/TECHNICAL_GUIDE.md). Если нужно **заменить существующего актёра 1:1** на длинном многосклеечном клипе (`>124f`), переключитесь на [`../09_character_and_garment_swap/SKILL.md`](../09_character_and_garment_swap/SKILL.md).
2. **Всегда:**
   - Держите `TEMP`, `TMP`, `TMPDIR` только в `V:\Tela_Cache\tmp\`, а все видео, аудио, логи и сессии — в `V:\Tela_Output\Sessions\...`.
   - Проверьте `nvidia-smi` до запуска; задайте `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `Spark=OFF`, `--ref-tokens full`, декодер `H3-VAE-MT FP16`.
   - Перед запуском DiT выведите **pre-flight сводку улучшайзеров**.
   - Проверьте, есть ли в исходном видео спокойный диалог — если есть, передавайте немой `<Video 1>` и `--audio generate`, чтобы H3 сам синхронизировал звуки засады/стрельбы/криков.
   - После рендера **обязательно** снимите `4 fps` контакт-лист, послушайте `.wav` и прогоните [`reference_code/night_grade_and_glitch.py`](reference_code/night_grade_and_glitch.py) (или его настройку под дневную/вечернюю сцену), если сырой H3 перенасытил героя или выдал плоские красные/зелёные кадры глитча.
3. **Запрещено:** складывать `.mp4` / веса / hardlink в `M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\`, трогать `C:` под кэш или менять заблокированные дефолты движка.

# `05_blender_to_web` — Быстрая инструкция для агента

1. Прочитай [`SKILL.md`](SKILL.md) и [`guides/PIPELINE_AND_OPTIMIZATION.md`](guides/PIPELINE_AND_OPTIMIZATION.md).
2. Для сборки модели в Blender по частям открой [`upstream/skills/blender-by-parts/SKILL.md`](upstream/skills/blender-by-parts/SKILL.md).
3. Для переноса готовой `.blend`-модели в Three.js открой [`upstream/skills/blender-to-web/SKILL.md`](upstream/skills/blender-to-web/SKILL.md) и [`upstream/skills/blender-to-web/references/heavy-model.md`](upstream/skills/blender-to-web/references/heavy-model.md).
4. **Правила среды:**
   - Все `.blend`, `.glb`, запечённые текстуры, `node_modules` и веб-сборки размещай строго на `V:\Tela_Output\Sessions\<YYYY-MM-DD>\<NNN_slug>\`.
   - `TEMP`, `TMP`, `TMPDIR` -> `V:\Tela_Cache\tmp\`.

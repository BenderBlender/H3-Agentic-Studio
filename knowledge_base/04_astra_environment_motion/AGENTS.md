# `04_astra_environment_motion` — Быстрая инструкция для агента

1. Прочитай [`SKILL.md`](SKILL.md) и [`upstream/AGENTS.md`](upstream/AGENTS.md).
2. Выбери нужный sub-skill в `upstream/skills/`:
   - `astra-motion-storyboard` / `astra-motion-first-cut` / `astra-motion-fine-tune`
   - `astra-environment-afterlight`
3. Для конкретных промптов и рецептов смотри [`upstream/docs/movez-astra-motion-prompts.md`](upstream/docs/movez-astra-motion-prompts.md) и [`upstream/docs/movez-astra-motion-examples.md`](upstream/docs/movez-astra-motion-examples.md).
4. **Правила среды:**
   - Исходные сборки, кэши, видео и тяжёлые текстуры пиши строго на `V:\Tela_Output\Sessions\<YYYY-MM-DD>\<NNN_slug>\` и `V:\Tela_Cache\tmp\`.
   - `node_modules` размещай только на `V:`, не на `M:`.

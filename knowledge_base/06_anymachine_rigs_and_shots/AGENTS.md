# `06_anymachine_rigs_and_shots` — Быстрая инструкция для агента

1. Прочитай [`SKILL.md`](SKILL.md) и [`guides/THREE_WAYS_AND_SPINNER.md`](guides/THREE_WAYS_AND_SPINNER.md).
2. Подробный пайплайн `AnyMachine` лежит в [`upstream/anymachine/anymachine-main/PIPELINE.md`](upstream/anymachine/anymachine-main/PIPELINE.md).
3. Подробный разбор шота `Spinner` (машина + улица + Houdini VDB + звук) — в [`upstream/blade_runner_spinner/blade-runner-2099-spinner-main/README.md`](upstream/blade_runner_spinner/blade-runner-2099-spinner-main/README.md).
4. **Правила среды:**
   - Исходные `.zip` архивы лежат на `F:\__ComfyUi_My\01\_Models2\__For_Agents\21_anymachine\`.
   - При запуске скриптов, распаковке `.glb` или рендере работай строго на `V:\Tela_Output\Sessions\<YYYY-MM-DD>\<NNN_slug>\`.
   - `TEMP`, `TMP`, `TMPDIR` -> `V:\Tela_Cache\tmp\`.

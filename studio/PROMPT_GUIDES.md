# Tela Studio — Installed Prompt Writing Guides

Agents and operators generating prompts for `tela` and **Tela Studio** should consult the local reference library in [`../docs/prompt_guides/`](../docs/prompt_guides/):

- [`../knowledge_base/INDEX.md`](../knowledge_base/INDEX.md) · [`../knowledge_base/01_previz_blocking_animation/SKILL.md`](../knowledge_base/01_previz_blocking_animation/SKILL.md) — **База знаний скиллов-проектов** (готовые пайплайны для Неона и Астры 6.3, роли, палитра маркеров, журнал экспериментов и стандарт [`HOW_TO_ADD_SKILL.md`](../knowledge_base/HOW_TO_ADD_SKILL.md)).
- **[`../knowledge_base/02_narrated_2d_cartoon/SKILL.md`](../knowledge_base/02_narrated_2d_cartoon/SKILL.md)** — рисованный 2D-мультфильм по фонограмме, от режиссуры и превиза до проверки дублей, шумов и английских субтитров.
- **[`../knowledge_base/12_temporal_desmear/SKILL.md`](../knowledge_base/12_temporal_desmear/SKILL.md)** (`v2.0`) — **по умолчанию для темпорального апскейла: `Chrono Trigger v3`** (`chrono_trigger`, коммерч., QA `9.3/10`) на сыром Stage 1 черновике **до** `LMS 1×` и `2K Tessera HQ6`. `tools/temporal_desmear_runner.py`, `--draft-temporal-upscale`, Studio `Video tab` + `Skill #12` (`/api/temporal-desmear/*`), Flow `15/41/40` (`desmear.chrono_trigger` + 2 готовых шаблона), демо `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\`.
- [`../docs/BLOCKING_WORKFLOW_GUIDE.md`](../docs/BLOCKING_WORKFLOW_GUIDE.md) — **3D-превиз и блокинг в Tela Flow**: стандарт по умолчанию **`v4fl_marked`** (`1/4` Ref-VAE `336×144` + 4 стиля `marked`/`cubes_color`/`cubes`/`detailed`), выбор LoRA/базы, 2K Regenerate и классическая альтернатива `:prompt` + пресеты ControlNet **A–D**.
- [`../docs/prompt_guides/TELA_PROMPTING_CHEATSHEET.md`](../docs/prompt_guides/TELA_PROMPTING_CHEATSHEET.md) — How `tela.exe` tokenizes prompts (`<Picture N>`, `<Video 1>`, `<Audio 1>`, `<d>...</d>`, `--first-frame` vs `--ref` rules), how Studio's AI prompt endpoints work, and copy-ready templates (Base H3, Ref2VA 6-section, Seedance 2.5, Hybrid Cinema JSON + H3).
- [`../docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_base_en.md`](../docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_base_en.md) — Official MiniMax-H3 `T2VA` / `I2VA` / `FL2VA` / `L2VA` Prompt Writing Guide.
- [`../docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md`](../docs/prompt_guides/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md) — Official MiniMax-H3 `Ref2VA` Full-Reference 6-section Rewrite Guide.
- [`../docs/prompt_guides/MINIMAX_H3_OFFICIAL_SKILL.md`](../docs/prompt_guides/MINIMAX_H3_OFFICIAL_SKILL.md) — Official MiniMax-H3 `h3-prompt-writing` skill workflow.
- [`../docs/prompt_guides/SEEDANCE_2_PROMPTS_GUIDE.md`](../docs/prompt_guides/SEEDANCE_2_PROMPTS_GUIDE.md) — Seedance 2.5 structured multimodal prompting & camera direction guide.

## Motion and camera from a blockout

For a standard Ref2VA draft in Studio, attach the guide as the first video in Multi-reference.
Enable **AI prompt: use Video 1 only for motion and camera** before asking the AI to write or expand the prompt.
This only changes the instructions to the prompt writer. It leaves manually entered prompts, reference order,
video conditioning strength and the Regenerate workflow unchanged.

Use the six H3 sections. In `subject_definitions` describe the subjects from the pictures first and define
`<Video 1>` last. In `summary` use `[reference generation]`. In `retention_analysis` state the design to
preserve for each subject, then give the video `weak_reference` for camera and motion only. Start
`detailed_description` with `[Shot 1]` and the finished appearance. Describe changes in time.
The AI receives the video tag, so include specific camera beats and blocking in the notes.

The [Riviera 5-second test](../Monociclo_Compare/Blocking_H3_5s/Prompt_Test/Compare.html)
used one seed. [Prompt 04](../Monociclo_Compare/Blocking_H3_5s/Prompt_Test/Best_H3.txt)
improved mechanical detail with some drift in the opening framing and timing.
For Tela CLI use the saved prompt as UTF-8 with `--prompt @path`, then pass the four image references
in order (machine, driver, passenger, coast) and the video. The [run manifest](../Monociclo_Compare/Blocking_H3_5s/Prompt_Test/test.json)
records the tested settings. A prompt role cannot prevent all appearance transfer from a video.

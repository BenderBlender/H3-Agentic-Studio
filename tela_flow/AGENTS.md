# Tela Flow — Роутер инструкций и базы знаний для агентов

Агент, работающий в нодовом редакторе `tela_flow/`, обязательно опирается на:

- **[`../knowledge_base/INDEX.md`](../knowledge_base/INDEX.md)** — база скиллов-проектов (для превиза см. [`../knowledge_base/01_previz_blocking_animation/SKILL.md`](../knowledge_base/01_previz_blocking_animation/SKILL.md)).
- **[`../knowledge_base/02_narrated_2d_cartoon/SKILL.md`](../knowledge_base/02_narrated_2d_cartoon/SKILL.md)** — рисованный 2D-мультфильм по фонограмме, от режиссуры и превиза до проверки дублей, шумов и английских субтитров.
- **[`../knowledge_base/07_banodoco_hivemind/SKILL.md`](../knowledge_base/07_banodoco_hivemind/SKILL.md)** (workspace-скилл [`.agents/skills/banodoco-hivemind/SKILL.md`](../.agents/skills/banodoco-hivemind/SKILL.md)) — быстрый read-only поиск практик, LoRA и воркфлоу MiniMax-H3 в базе Banodoco Hivemind / `brain-of-bndc`. Используйте проактивно при добавлении новых нод/PR и разборе проблем.
- **[`../knowledge_base/08_tessera_and_sam3_refinement/SKILL.md`](../knowledge_base/08_tessera_and_sam3_refinement/SKILL.md)** — `Tessera B4p` (`σ=0.90→0`, Spark OFF), `Motion_Repair 0.5` *(⚠ траектория камеры!)*, `tile_safe` против дубликатов (`001_robbie_dream`) и `SAM3` (`h3.sam3_refine`).
- **[`../knowledge_base/09_character_and_garment_swap/SKILL.md`](../knowledge_base/09_character_and_garment_swap/SKILL.md)** — замена персонажа и одежды: новый пак `char_swap` (`char.swap`, `wearact.tryon`), расширенный `h3.sam3_refine` (`replace_mode=grey_mannequin`, `full_frame`, `detail_contrast=-0.2`) и 4 шаблона (`char_swap_openjutsu_default`, `char_swap_viggle_fallback`, `char_swap_preprocessor_map_multi`, `wearact_garment_tryon`).
- **[`../knowledge_base/HOW_TO_ADD_SKILL.md`](../knowledge_base/HOW_TO_ADD_SKILL.md)** — правила оформления и сохранения новых проектных скиллов.
- **[`../docs/TELA_FLOW_AGENT_GUIDE.md`](../docs/TELA_FLOW_AGENT_GUIDE.md)** — справочник 13 паков, 34 нод, 31 шаблона, API `/api/flow/*` и CLI.
- **[`../docs/BLOCKING_WORKFLOW_GUIDE.md`](../docs/BLOCKING_WORKFLOW_GUIDE.md)** — 3D-превиз и блокинг: стандарт по умолчанию **`v4fl_marked`** (`1/4` Ref-VAE `336×144` + `FL2VA` + `Turbo v4`), альтернативы `v4ref`/`base25` и пресеты ControlNet **A–D**.

**Диски и жёсткие ссылки:** сессии, видео и кэш — только на `V:\` (`V:\Tela_Output\Sessions`, `V:\Tela_Cache\tmp`); копирование только побайтно (`copy_file_verified`, без жёстких ссылок); перед запуском CLI проверьте `nvidia-smi` на отсутствие чужих GPU-задач. Перед каждой генерацией выводите читаемую **pre-flight сводку улучшайзеров**, а при включении `Motion_Repair` предупреждайте о сдвиге траектории камеры и спрашивайте пользователя ON/OFF.

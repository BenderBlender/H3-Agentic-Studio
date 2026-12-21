# Tela Studio — Роутер инструкций и базы знаний для агентов

Любой агент, попавший в каталог `studio/` или подключившийся к Studio напрямую, может сразу опираться на накопленные скиллы проекта:

- **[`../knowledge_base/INDEX.md`](../knowledge_base/INDEX.md)** — каталог переиспользуемых скиллов-проектов (превиз, стили анимации, проверенные пайплайны и логи).
- **[`../knowledge_base/01_previz_blocking_animation/SKILL.md`](../knowledge_base/01_previz_blocking_animation/SKILL.md)** — готовый скилл по 3D-превизу (v2.0, стандарт по умолчанию **`v4fl_marked`** и `1/4` Ref-VAE для `marked` / `cubes_color` / `cubes` / `detailed`, а также выбор `v4ref` / `base25` / ControlNet **A–D**).
- **[`../knowledge_base/02_narrated_2d_cartoon/SKILL.md`](../knowledge_base/02_narrated_2d_cartoon/SKILL.md)** — рисованный 2D-мультфильм по фонограмме, от режиссуры и превиза до проверки дублей, шумов и английских субтитров.
- **[`../knowledge_base/07_banodoco_hivemind/SKILL.md`](../knowledge_base/07_banodoco_hivemind/SKILL.md)** (workspace-скилл [`.agents/skills/banodoco-hivemind/SKILL.md`](../.agents/skills/banodoco-hivemind/SKILL.md)) — быстрый read-only поиск находок, настроек, LoRA и воркфлоу по **MiniMax-H3** в корпусе Banodoco Hivemind / `brain-of-bndc` через `hivemind_h3.py`. Используйте проактивно при добавлении новых компонентов/PR и поиске решений сложных проблем.
- **[`../knowledge_base/08_tessera_and_sam3_refinement/SKILL.md`](../knowledge_base/08_tessera_and_sam3_refinement/SKILL.md)** — `Tessera B4p` (`σ=0.90→0`, Spark OFF), `Motion_Repair 0.5` *(⚠ предупреждать про сдвиг траектории камеры и спрашивать ON/OFF!)*, обязательная **pre-flight сводка улучшайзеров**, `tile_safe` против дубликатов (`001_robbie_dream`) и `SAM3` плавающая маска.
- **[`../knowledge_base/HOW_TO_ADD_SKILL.md`](../knowledge_base/HOW_TO_ADD_SKILL.md)** — единый стандарт, куда и как сохранять новый скилл-проект, шаблоны, превью на `M:` и видео на `V:`.
- **[`PROMPT_GUIDES.md`](PROMPT_GUIDES.md)** — локальные гайды промптинга H3 / Seedance.
- **[`../docs/TELA_FLOW_AGENT_GUIDE.md`](../docs/TELA_FLOW_AGENT_GUIDE.md)** · **[`../docs/BLOCKING_WORKFLOW_GUIDE.md`](../docs/BLOCKING_WORKFLOW_GUIDE.md)** — документация Tela Flow (22 шаблона) и превиза/блокинга.
- **[`../AGENTS.md`](../AGENTS.md)** · **[`../START_HERE.md`](../START_HERE.md)** — общие правила установки, диски `V:`/`M:` и запрет жёстких ссылок.
- **Обязательно перед любой генерацией:** выводите читаемую **pre-flight сводку улучшайзеров** (профиль, LoRA, `Motion_Repair`, Sigma Refiner, Distance Attn, Spark, CodecOPSD, размеры рефов, Stage 2 `σ`/`prompt_mode`, `SAM3`). При активном `Motion_Repair` всегда предупреждайте про лёгкий сдвиг траектории камеры и спрашивайте пользователя ON/OFF.

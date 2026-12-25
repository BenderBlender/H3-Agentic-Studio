# Скилл #12 · Темпоральный апскейл MiniMax-H3 (`12_temporal_desmear`, `v2.1` — `LMS Chrono` по умолчанию)

Этот раздел базы знаний хранит **рабочий стандарт по умолчанию `(Черновик) + (LMS Chrono)` (`28.9 мин / 15 с`, коммерч.)**, **запасной HQ-вариант `Хроно Черновик + (LMS Chrono)` (`56.5 мин / 15 с`, `#1` резкость и рампа)**, сырой `Chrono Trigger v3` (`27.6 мин`, QA `9.3/10`) и результаты бенчмарка `25/25` (`R_raw`, `R_lms`, `D_raw`, `D_lms`, `L_raw`) — полностью **без ComfyUI**. Обычные спокойные черновики остаются на быстром `LMS 1×` (`12.8 мин`).

> **Для быстрого чтения:** откройте печатный справочник **[`README_RU.pdf`](README_RU.pdf)** или постоянную витрину демонстрационных видео на `V:`:
> [Compare_Temporal_Desmear.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [Compare_Blind.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Blind.html) · [REPORT.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · [README демо-архива](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/README.md) · *(в Studio: `/api/temporal-desmear/demos/Compare_Temporal_Desmear.html`)*

## Что внутри папки

- [`SKILL.md`](SKILL.md) — главный документ: как работает смаз `1-4-4-4`, таблица выбора (победители сверху) и пошаговый пайплайн.
- [`guides/AGENT_DECISION_PLAYBOOK.md`](guides/AGENT_DECISION_PLAYBOOK.md) — **пособие для агентов по всем 5 тестам (`25/25`)**: дерево решений, 7 сценариев и шпаргалка по регулировкам.
- [`AGENTS.md`](AGENTS.md) — краткая памятка правил и ограничений для любого агента.
- [`guides/TEMPORAL_DESMEAR_MATRIX.md`](guides/TEMPORAL_DESMEAR_MATRIX.md) — полная таблица таймингов и окупаемости (Качество / Время), C++-патчи, 7 обнаруженных граблей и инвентарь весов на `V:` с SHA256 и лицензиями.
- [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) — все 5 таблиц метрик (`R_raw`, `R_lms`, `D_raw`, `D_lms`, `L_raw`), абляция `v1 vs v2`, абляция постобработки `ReTime`, визуальный разбор 1:1 кропов и кликабельные ссылки на **все 25 роликов** и 5 сеток.
- [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) — разделение обязанностей для Неона и Астры 6.3.
- [`templates/`](templates/) — готовые PowerShell-шаблоны запуска (`ReTime + vae_roundtrip`, `HyRo34 V3`, `De-RoPE`).
- [`reference_code/README.md`](reference_code/README.md) — карта Python-портов в `tools/temporal_desmear/` (`20/20` тестов) и изолированной сборки `bin_retime/tela_retime.exe`.
- [`examples/`](examples/) — 10 лёгких JPG-листов 1:1 кропов (`< 1 МБ` каждый), включая `09_cliff_jump_lms_chrono_ablation.jpg` и `10_cliff_jump_ramp_shake_strip.jpg`.

## Когда брать какую систему (правило эскалации «от быстрого к эталонному»)

- **По умолчанию для темпорального апскейла (`v2.1`):** **`(Черновик) + (LMS Chrono)` (`lms_chrono`, 1 проход `h3_lms_restore.py --chrono-trigger`, `28.9 мин / 15 с`, коммерч.)** — сохраняет резкость (`ten_all +14.23%`), `ghost 0.3347 (#1)` и тряску рампы (`ramp_res 4.799 #1`). Готовый шаблон: [`templates/run_chrono_trigger_standard.ps1`](templates/run_chrono_trigger_standard.ps1).
- **Запасной HQ-вариант:** **`Хроно Черновик + (LMS Chrono)` (`chrono_lms_chrono_hq`, 2 прохода, `56.5 мин / 15 с`)** — `#1` по всем метрикам резкости (`lap_all +16.61%`, `ten_all +23.56%`) и рампы (`ramp_osc 111.9%`), `-Mode hq`.
- **Спокойные черновики:** остаются на быстром **`LMS 1×` (`12.8 мин / 15 с`)**.
- **Альтернативы:** сырой `Chrono Trigger v3` (`27.6 мин`, QA `9.3/10`), `MAINodes De-RoPE` (`6.3–8.1 мин`, коммерч., `ΔE 9.4–12.6`), `HyRo34 V3` (**`CC BY-NC 4.0`**, некоммерч., короткие всплески), `Alex240z ReTime + vae_roundtrip` (`10.5–29 мин`, эталон плоской 2D-туши, `h3_1_5mp ×2`).
- **Интеграция:** запускать на **сыром `1×` черновике ДО `2K Tessera HQ6`**. Доступно в **Tela Flow** (`15/41/41`, `desmear.chrono_trigger`, `upscale.lms_restore(chrono_trigger)` + шаблоны `temporal_upscale_chrono_standard` / `temporal_upscale_chrono_hq` / `temporal_upscale_chrono_1x`), **Tela Studio** (селектор в Video `Basic/Pro` + карточка `Skill #12 · v2.1` + `/api/temporal-desmear/*`) и CLI `tools/temporal_desmear_runner.py` / `h3_regenerate_workflow.py --draft-temporal-upscale lms_chrono|chrono_lms_chrono_hq|chrono_trigger`.

## Готовые промпты для владельца (копируйте в чат)

> **Очистить смаз на 2D-мультфильме или коммерческом шоте (ReTime):**
> «Открой `knowledge_base/12_temporal_desmear/SKILL.md`. Примени `Alex240z ReTime (author_pika)` с постобработкой `vae_roundtrip` к ролику `[путь к draft.mp4]` без ComfyUI (шаблон `templates/run_retime_vae_roundtrip.ps1`). Перед запуском выведи pre-flight сводку с суммарными мегапикселями референсов и прогнозом времени.»

> **Быстро убрать смаз на некоммерческом реализм-шоте (HyRo34 V3):**
> «Открой `knowledge_base/12_temporal_desmear/SKILL.md`. Проект некоммерческий (`CC BY-NC 4.0` подтверждаю). Примени `HyRo34 V3 (author_ultra_v2)` к `[draft.mp4 + draft.safetensors]` (шаблон `templates/run_hyro_ultra_v2.ps1`), проверь `ffprobe` и сними `peaks.jpg` 1:1 кропы против исходника.»

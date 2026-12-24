# Скилл #12 · Устранение смаза быстрых движений в MiniMax-H3 (`12_temporal_desmear`)

Этот раздел базы знаний хранит результаты независимого сравнения **`20/20`** трёх ведущих систем темпорального де-смира для **MiniMax-H3** в их истинных авторских конфигурациях — полностью **без ComfyUI** — и готовые скрипты для повторного использования.

> **Для быстрого чтения:** откройте печатный справочник **[`README_RU.pdf`](README_RU.pdf)** или постоянную витрину демонстрационных видео на `V:`:
> [Compare_Temporal_Desmear.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [Compare_Blind.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Blind.html) · [REPORT.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · [README демо-архива](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/README.md) · *(в Studio: `/api/temporal-desmear/demos/Compare_Temporal_Desmear.html`)*

## Что внутри папки

- [`SKILL.md`](SKILL.md) — главный документ: как работает смаз `1-4-4-4`, таблица выбора (победители сверху) и пошаговый пайплайн.
- [`AGENTS.md`](AGENTS.md) — краткая памятка правил и ограничений для любого агента.
- [`guides/TEMPORAL_DESMEAR_MATRIX.md`](guides/TEMPORAL_DESMEAR_MATRIX.md) — полная таблица таймингов и окупаемости (Качество / Время), C++-патчи, 7 обнаруженных граблей и инвентарь весов на `V:` с SHA256 и лицензиями.
- [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) — все 4 таблицы метрик (`R_raw`, `R_lms`, `D_raw`, `D_lms`), абляция `v1 vs v2`, абляция постобработки `ReTime`, визуальный разбор 1:1 кропов и кликабельные ссылки на **все 20 роликов** и 4 сетки `3×2`.
- [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) — разделение обязанностей для Неона и Астры 6.3.
- [`templates/`](templates/) — готовые PowerShell-шаблоны запуска (`ReTime + vae_roundtrip`, `HyRo34 V3`, `De-RoPE`).
- [`reference_code/README.md`](reference_code/README.md) — карта Python-портов в `tools/temporal_desmear/` (`20/20` тестов) и изолированной сборки `bin_retime/tela_retime.exe`.
- [`examples/`](examples/) — 6 лёгких JPG-листов 1:1 кропов (`< 1 МБ` каждый) с пиковыми кадрами движения.

## Когда брать какую систему (правило эскалации «от быстрого к эталонному»)

- **Ступень 1 (быстро, `~6–9 мин / 5 с`):** сначала **`HyRo34 V3 (author_ultra_v2)`** (некоммерч. **`CC BY-NC 4.0`**, лучшее сохранение цвета/поз/вывесок, чистый DiT `1.6–1.7 мин`) или **`MAINodes De-RoPE`** (коммерчески допустимо по лицензии H3, макс. резкость искр/брызг, возможен дрейф `ΔE 10–12` и фоновых надписей).
- **Ступень 2 (макс. качество, `~12–29 мин / 5 с`):** **`Alex240z ReTime + vae_roundtrip`** (эталон контуров 2D-анимации и боя; `12.5–13.1 мин` на `2.2 Мп` рефах, `26–29 мин` на `14 Мп` `:max` — переключение `ref_image_size=h3_1_5mp` ускоряет в `~2×`).
- **Интеграция:** запускать на **`1×` черновике ДО `2K Tessera HQ6`**. Доступно в **Tela Flow** (`15/40/38`, ноды `desmear.hyro_v3`, `desmear.derope`, `desmear.retime` + 3 шаблона), **Tela Studio** (карточка `Skill #12` с регулировками и `/api/temporal-desmear/*`) и CLI `tools/temporal_desmear_runner.py`.

## Готовые промпты для владельца (копируйте в чат)

> **Очистить смаз на 2D-мультфильме или коммерческом шоте (ReTime):**
> «Открой `knowledge_base/12_temporal_desmear/SKILL.md`. Примени `Alex240z ReTime (author_pika)` с постобработкой `vae_roundtrip` к ролику `[путь к draft.mp4]` без ComfyUI (шаблон `templates/run_retime_vae_roundtrip.ps1`). Перед запуском выведи pre-flight сводку с суммарными мегапикселями референсов и прогнозом времени.»

> **Быстро убрать смаз на некоммерческом реализм-шоте (HyRo34 V3):**
> «Открой `knowledge_base/12_temporal_desmear/SKILL.md`. Проект некоммерческий (`CC BY-NC 4.0` подтверждаю). Примени `HyRo34 V3 (author_ultra_v2)` к `[draft.mp4 + draft.safetensors]` (шаблон `templates/run_hyro_ultra_v2.ps1`), проверь `ffprobe` и сними `peaks.jpg` 1:1 кропы против исходника.»

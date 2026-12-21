<h1 align="center">H3-Agentic-Studio</h1>

<p align="center">
  <b>Агентная студия и нодовый редактор для MiniMax-H3: 2K-рефайнер Tessera 2D Tiles, SAM3-рефайн плавающей маски, 3D-превиз/блокинг и нативный C++20/CUDA движок <code>tela</code> (v0.5.20)</b>
</p>

<p align="center">
  <a href="#интерфейсы"><b>Интерфейсы (Studio &amp; Flow)</b></a> ·
  <a href="#демонстрация"><b>Демо-видео и сравнения</b></a> ·
  <a href="#ключевые-возможности"><b>Возможности</b></a> ·
  <a href="#быстрый-старт"><b>Быстрый старт</b></a> ·
  <a href="#структура-репозитория"><b>Структура</b></a> ·
  <a href="docs/TELA_FLOW_AGENT_GUIDE.md"><b>Гайд Tela Flow</b></a> ·
  <a href="knowledge_base/INDEX.md"><b>База знаний</b></a>
</p>

---

**H3-Agentic-Studio** — это локальная агентная среда для генерации видео, аудио, замены персонажей/объектов и 16 MP изображений на семействе моделей **MiniMax-H3** (`Ref2VA`, `FL2VA`, `MiniMax-H3-Image`, `pi-H3`, `Viggle Remake`), построенная поверх модифицированного C++20/CUDA движка [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela).

Проект объединяет три слоя работы:
1. **Studio (`/`)** — веб-интерфейс (режимы **Новичок** и **Профи**) с очередью задач, термоконтролем GPU, прогретым сервером и синхронным A/B-предпросмотром.
2. **Flow (`/flow`)** — нодовый редактор пайплайнов (**11 паков, 28 нод, 23 шаблона**) с сухой валидацией (`plan`), кэшированием, пошаговой телеметрией `[tela:perf]` и встраиванием графа в метаданные MP4.
3. **Агентная инфраструктура, MCP и База знаний** — [`studio/mcp_server.py`](studio/mcp_server.py), CLI [`tela_flow`](tela_flow/), база знаний проектных пайплайнов ([`knowledge_base/`](knowledge_base/INDEX.md)), скилл поиска по опыту сообщества **Banodoco Hivemind** ([`.agents/skills/banodoco-hivemind/`](.agents/skills/banodoco-hivemind/SKILL.md)) и гайды по промптингу ([`docs/prompt_guides/`](docs/prompt_guides/)).

---

## Интерфейсы

### 1. Studio — режим «Новичок» (Basic)
Пошаговый интерфейс для быстрой замены персонажа (`Ref2VA` / `Viggle`), генерации видео и фото с выбором стиля, пресетами и синхронизированным окном сравнения «Рядом / Шторка».

<p align="center">
  <img src="docs/assets/tela-studio-basic.png" alt="H3-Agentic-Studio — режим Новичок (Basic)" width="100%">
</p>

### 2. Studio — режим «Профи» (Pro)
Полный контроль над движком, чекпоинтами, мульти-референсами (`<Picture 1..9>`), форматами промптов (`Краткая фраза` / `H3 Шестисекционный формат`), AI-помощником промптов, окнами MultiDiffusion, памятью и адаптерами (`RefMod`, `LoRA`, `ControlNet`).

<p align="center">
  <img src="docs/assets/tela-studio-pro.png" alt="H3-Agentic-Studio — режим Профи (Pro)" width="100%">
</p>

### 3. Flow — нодовый редактор (`/flow`)
Визуальный граф-редактор с библиотекой из **23 готовых шаблонов** (включая двухпроходный `Tessera B4p` / `Open H3 Regenerate 2K`, `SAM3 Floating-Mask Refine`, `3D-превиз v4fl_marked`, `ControlNet Union 2.0`, `RelayVSR` / `SeedVR2` апскейл и A/B-сравнение веток), инспектором параметров, историей сессий и телеметрией.

<p align="center">
  <img src="docs/assets/tela-flow.png" alt="H3-Agentic-Studio Flow — нодовый редактор графов" width="100%">
</p>

---

## Демонстрация

### Видео-примеры (сжатый 1280px предпросмотр из 2K-рендеров `2688×1152`)

| Tessera 2D Tiles `B4p` (`σ=0.90→0`, Spark OFF) | SAM3 Floating-Mask Object Replace (`h3.sam3_refine`) |
|:---:|:---:|
| [▶ Смотреть `demo_tessera_b4p.mp4` (8.9 MB)](docs/assets/demo_tessera_b4p.mp4) | [▶ Смотреть `demo_sam3_car_replace.mp4` (11.1 MB)](docs/assets/demo_sam3_car_replace.mp4) |

<details>
<summary><b>Встроенный видеоплеер (GitHub Web)</b></summary>

https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_tessera_b4p.mp4

https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_sam3_car_replace.mp4

</details>

### Сравнения качества (`knowledge_base/08_tessera_and_sam3_refinement`)

| Tessera `B4p` (`σ=0.90→0`) vs `B4o` / `B4l` / `B4m` | SAM3 Crop & Stitch: до и после рефайна |
|:---:|:---:|
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/01_tessera_b4p_vs_b4o_b4l_b4m_sofia.jpg" width="100%" alt="Tessera B4p vs B4o B4l B4m"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/05_sam3_sofia_before_after.jpg" width="100%" alt="SAM3 Sofia Before and After"> |
| **Tight Stitch Fix:** устранение тёплого ореола по краю маски | **Tile-Safe Prompt Mode:** защита от клонирования субъектов на пустом фоне |
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/21_sam3_v5_halo_tight_stitch_fix.jpg" width="100%" alt="SAM3 Tight Stitch Halo Fix"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/08_robbie_dream_cat_duplication_fix.jpg" width="100%" alt="Tile-Safe Anti-Duplication"> |

---

## Ключевые возможности

- **Stage 2 2K-рефайнер `Tessera 2D Tiles B4p` (дефолт)** ([`tools/h3_tessera_refine.py`](tools/h3_tessera_refine.py), [`knowledge_base/08_tessera_and_sam3_refinement/`](knowledge_base/08_tessera_and_sam3_refinement/SKILL.md)):
  - Рецепт `tessera_lms` (`σ = 0.90 → 0.65 → 0.35 → 0.0`, `Spark OFF`, `TaoMate-H3 1.0:branch + LMS v1.0 r64 0.85:branch`, `CFG 1`, `--spatial-tile high_vram`, `--video-ref-crop per_tile`, `--dc-match frame`, `--frame-match dc_transient`) + пресет **`HQ 5-step`** (`tessera_lms_hq5`, `0.75..0.0`).
  - Режим **`--prompt-mode tile_safe`** для широких сцен с пустым небом/водой — предотвращает дублирование `<Picture N>` объектов в пустых тайлах на высоком `σ`.
  - Классический **`Open H3 Regenerate 2K`** (`IC up4_nosharp` / `IC hf8` / `Classic 5-step`) сохранён как выбираемый профиль ([`docs/OPEN_H3_REGENERATE.md`](docs/OPEN_H3_REGENERATE.md)).
- **`SAM3 Floating-Mask Crop & Stitch v6` (`h3.sam3_refine`)** ([`tools/h3_sam3_crop_stitch.py`](tools/h3_sam3_crop_stitch.py), [`tela_flow/packs/sam3_refine/`](tela_flow/packs/sam3_refine/pack.py)):
  - Точечная доработка или замена отдельных персонажей/объектов (включая реквизит вроде флага или автомобиля) по трекинг-маске `0..N-1` с вычитанием перекрытий (без заполнения перекрытых кадров).
  - **Бесшовная склейка сегментов (`causal_overlap_frames=9`):** каждый следующий сегмент получает 9 отрендеренных контекстных кадров (3 каузальных слота VAE) с `mask=0`, что убирает скачки масштаба и формы на стыках.
  - **Анти-ореол `RUN B` по умолчанию:** `grow_shape=round`, `feather_mode=outward`, `diff_diffusion=on` (`softness=0.2`), `mask_token_align=on`, `k_mask_levels=256`, `grow=6/feather=6/stitch=0/5/close=0` (`−79%` тёплого ореола на солнечных контурах).
  - **Планировщик кропа и реверс:** опциональный детерминированный планировщик `--crop-planner lp_tracked` (HiGHS LP, 0 вылетов за бокс) и `--reverse-shot` (улучшает чёткость удаляющихся объектов).
  - **Обязательный предпросмотр маски (`*_mask_preview.mp4/.jpg`):** генерируется при каждом запуске и доступен в Flow прямо на карточке ноды (`Видео / Маска / ↗ MP4`) и в инспекторе.
  - Дефолтный пресет **`taomate_lms`** с эскалацией (`base_25` / `ref2v_turbo_v4` → `ref2v_turbo8`), управлением весом LoRA и пользовательскими LoRA-файлами.
- **Маска перегенерации аудио (`--audio-mask`):** в `tela.sampler_config` добавлена выборочная перегенерация аудиоинтервалов (`0.4s-1.0s,2.2s-3.0s[:invert]`) при `audio_mode=forced`.
- **Улучшенный Stage 1 (Draft `#10`) и `Motion_Repair 0.5`:**
  - Базовый черновик `#10` (`turbo_8step_dynamic_cfg`, `FL2VA INT8`, `Spark OFF`, `FP16 Ref VAE`, `CodecOPSD OFF` по умолчанию).
  - Опциональный `Motion_Repair 0.5` (`--draft-profile turbo_v4_mr05`) повышает резкость и стабильность (`lap_var +47%`), с обязательным предупреждением о лёгком сдвиге траектории камеры.
  - Единые правила размеров референсов: `:match` по умолчанию для одиночного прохода и `:max` для двухпроходного `Regenerate 2K` / `Tessera`.
- **3D-превиз и блокинг-анимация** ([`docs/BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md)):
  - Стандарт `v4fl_marked` (`1/4` Ref-VAE + `FL2VA` + `Turbo v4`), альтернативы `v4ref`, `base25` и пресеты Depth ControlNet **A–D** (`:prompt`).
- **Апскейлеры и пост-обработка:** встроенный 3D latent upscaler (`SelfLift`), `RelayVSR` (×2 / ×4) и `SeedVR2` (3B INT8).
- **Термоконтроль GPU и агентный стек** ([`docs/STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md)):
  - Автоматический duty-лимит температуры GPU, прогретый сервер (`warm_server.py`), кэширование KV-префиксов Qwen3-VL, обязательная pre-flight сводка улучшайзеров, HTTP API `/api/flow/*`, MCP-сервер ([`studio/mcp_server.py`](studio/mcp_server.py)) и поиск по корпусу **Banodoco Hivemind** ([`knowledge_base/07_banodoco_hivemind/`](knowledge_base/07_banodoco_hivemind/SKILL.md)).

---

## Быстрый старт

### Требования
- **OS:** Windows 10/11 (x64), NVIDIA GPU (рекомендуется RTX 3090 / 4090 / Blackwell; поддерживается стриминг от 6 GB VRAM)
- **Python:** 3.10+ (`studio_requirements.txt`)
- **Нативный движок:** собранный `bin/tela.exe` (исходники в [`native/`](native/)) и веса MiniMax-H3 (по умолчанию на `V:\Tela_Models`)

### Установка зависимостей Python
```powershell
pip install -r studio_requirements.txt
```

### Запуск интерфейсов
- **Studio (обычный интерфейс):**
  ```bat
  start_tela_studio.bat
  ```
- **Flow (нодовый редактор `/flow`):**
  ```bat
  start_tela_flow.bat
  ```
- **Проверка окружения (без запуска GPU):**
  ```bat
  check_doctor.bat
  ```

> **Примечание по путям и секретам:** локальные пути к моделям, кэшу и сессиям настроены в `.bat`-лаунчерах (по умолчанию `V:\Tela_Models`, `V:\Tela_Cache`, `V:\Tela_Output`). Персональный файл `studio_config.json` и локальные бинарники (`bin/`, `_build/`, `work/`) исключены через `.gitignore`.

---

## Структура репозитория

| Путь | Назначение |
|---|---|
| [`studio/`](studio/) | Веб-сервер FastAPI (`app.py`), UI (`static/index.html`), очередь задач, термоконтроль и MCP-сервер |
| [`tela_flow/`](tela_flow/) | Нодовый редактор: 11 паков, 28 нод, 23 шаблона, компилятор графов, CLI и HTTP API |
| [`native/`](native/) | Исходный код C++20/CUDA движка `tela` (ядра, граф, сэмплер, квантование INT4/W4A8/NVFP4) |
| [`tools/`](tools/) | `Tessera B4p`, `SAM3 Crop & Stitch`, `Open H3 Regenerate 2K`, апскейлеры (`RelayVSR`, `SeedVR2`) и диагностика |
| [`knowledge_base/`](knowledge_base/) | База знаний скиллов-проектов (3D-превиз, анимация, Tessera & SAM3, Banodoco Hivemind) |
| [`docs/`](docs/) | Документация архитектуры, Flow, Regenerate 2K, блокинга и гайды по промптингу |
| [`skills/`](skills/) & [`.agents/`](.agents/) | Скиллы для ИИ-агентов (включая `banodoco-hivemind`) |
| [`studio_tests/`](studio_tests/) | Модульные тесты воркфлоу, Tessera, SAM3 и Studio |

---

## Благодарности и лицензия

Движок инференса основан на [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela). Лицензия указана в [`LICENSE`](LICENSE).

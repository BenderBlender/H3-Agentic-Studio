<h1 align="center">H3-Agentic-Studio</h1>

<p align="center">
  <b>Агентная студия и нодовый редактор для MiniMax-H3: 2K-рефайнер Tessera HQ6, TaoMate RefVSR, SAM3 v6, Character &amp; Garment Swap (Grey Mannequin / WearAct), 3D-превиз и C++20/CUDA движок <code>tela</code> (v0.5.26-hq)</b>
</p>

<p align="center">
  <a href="#интерфейсы"><b>Интерфейсы (Studio &amp; Flow)</b></a> ·
  <a href="#демонстрация"><b>Демо-видео и сравнения</b></a> ·
  <a href="#ключевые-возможности"><b>Новые системы и возможности</b></a> ·
  <a href="#быстрый-старт"><b>Быстрый старт</b></a> ·
  <a href="#структура-репозитория"><b>Структура</b></a> ·
  <a href="docs/TELA_FLOW_AGENT_GUIDE.md"><b>Гайд Tela Flow</b></a> ·
  <a href="knowledge_base/INDEX.md"><b>База знаний</b></a>
</p>

---

**H3-Agentic-Studio** — это локальная агентная среда для генерации видео, аудио, замены персонажей/одежды и 16 MP изображений на семействе моделей **MiniMax-H3** (`Ref2VA`, `FL2VA`, `MiniMax-H3-Image`, `pi-H3`, `Viggle Remake`, `WearAct`), построенная поверх модифицированного C++20/CUDA движка [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela).

Проект объединяет три слоя работы:
1. **Studio (`/`)** — веб-интерфейс (режимы **Новичок** и **Профи**) с очередью задач, термоконтролем GPU, системой выбора пресетов замены (`/api/swap/systems`), прогретым сервером и синхронным A/B-предпросмотром.
2. **Flow (`/flow`)** — нодовый редактор пайплайнов (**13 паков, 34 ноды, 32 шаблона**) с сухой валидацией (`plan`), кэшированием, пошаговой телеметрией `[tela:perf]` и встраиванием графа в метаданные MP4.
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
Визуальный граф-редактор с библиотекой из **32 готовых шаблонов** (включая `Tessera HQ6` / `TaoMate RefVSR` 2K, `SAM3 Floating-Mask Refine v6`, `OpenJutsu Hybrid 15s Object Swap`, `Character & Garment Swap`, `3D-превиз v4fl_marked`, `ControlNet Union 2.0`, `RelayVSR` / `SeedVR2` апскейл и A/B-сравнение веток), инспектором параметров, историей сессий и телеметрией.

<p align="center">
  <img src="docs/assets/tela-flow.png" alt="H3-Agentic-Studio Flow — нодовый редактор графов" width="100%">
</p>

---

## Демонстрация

### Видео-примеры новых систем (сжатый предпросмотр для GitHub)

| Tessera HQ6 (`2D_Conv_v1` + `H3-VAE-MT FP16`) | Character Swap: `OpenJutsu Grey Mannequin + base_25` |
|:---:|:---:|
| [▶ Смотреть `demo_tessera_hq6.mp4` (1.7 MB)](docs/assets/demo_tessera_hq6.mp4) | [▶ Смотреть `demo_char_swap_grey_mannequin.mp4` (6.8 MB)](docs/assets/demo_char_swap_grey_mannequin.mp4) |
| **WearAct-480p (3-panel Garment Try-On)** | **OpenJutsu 15s + FlatGrey + RelayVSR ×2 (`2688×1152`)** |
| [▶ Смотреть `demo_wearact_3panel.mp4` (6.8 MB)](docs/assets/demo_wearact_3panel.mp4) | [▶ Смотреть `demo_openjutsu_car_hybrid.mp4` (11.1 MB)](docs/assets/demo_openjutsu_car_hybrid.mp4) |

<details>
<summary><b>Встроенные видеоплееры (GitHub Web)</b></summary>

**OpenJutsu 15s + FlatGrey + RelayVSR ×2 (Гибридная замена объекта 2688×1152)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_openjutsu_car_hybrid.mp4

**Tessera HQ6 (2K Refiner)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_tessera_hq6.mp4

**OpenJutsu Grey Mannequin + base_25 (15s Character Swap)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_char_swap_grey_mannequin.mp4

**WearAct-480p (Garment Try-On 3-Panel)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_wearact_3panel.mp4

**SAM3 Floating-Mask Replace**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_sam3_car_replace.mp4

**Tessera B4p (`σ=0.90→0`, Spark OFF)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_tessera_b4p.mp4

</details>

### Сравнительные матрицы качества (`knowledge_base/08` & `09`)

| Матрица систем замены персонажа (15s / 362f) | WearAct-480p: примерка одежды |
|:---:|:---:|
| <img src="knowledge_base/09_character_and_garment_swap/examples/01_full15s_all_systems_matrix.jpg" width="100%" alt="Character Swap Systems Matrix"> | <img src="knowledge_base/09_character_and_garment_swap/examples/03_wearact_emerald_suit_hires.jpg" width="100%" alt="WearAct Emerald Suit"> |
| **OpenJutsu 15s + FlatGrey + RelayVSR ×2 (финал без швов)** | **RelayVSR ×2 vs SeedVR2-7B-Sharp (композит на нативный фон)** |
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/29_openjutsu_car_final_best_relayvsr.jpg" width="100%" alt="OpenJutsu Car Final Best RelayVSR"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/30_openjutsu_car_relay_vs_seedvr2_7b.jpg" width="100%" alt="RelayVSR vs SeedVR2-7B-Sharp"> |
| **Tessera `B4p` (`σ=0.90→0`) vs `B4o` / `B4l` / `B4m`** | **SAM3 Crop & Stitch: до и после рефайна** |
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/01_tessera_b4p_vs_b4o_b4l_b4m_sofia.jpg" width="100%" alt="Tessera B4p vs B4o B4l B4m"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/05_sam3_sofia_before_after.jpg" width="100%" alt="SAM3 Sofia Before and After"> |

---

## Ключевые возможности

- **Stage 2 2K-рефайнер `Tessera HQ6` (новый дефолт `Tela v0.5.26-hq`) + `TaoMate RefVSR`** ([`tools/h3_tessera_refine.py`](tools/h3_tessera_refine.py), [`tools/h3_latent_upscale.py`](tools/h3_latent_upscale.py)):
  - **`Tessera HQ6` (`tessera_lms_hq6`):** 5 шагов `σ = 0.90, 0.74, 0.58, 0.40, 0.20, 0.0`, `seam-overlap=96`, **`2D_Conv_v1` (tier 3)**, автодекодер **`H3-VAE-MT FP16`**, `Spark OFF`, `TaoMate-H3 1.0:branch + LMS v1.0 r64 0.85:branch`, `CFG 1`.
  - **`TaoMate RefVSR` (`#452` standalone FP32 `r128`):** 2-шаговый апскейл (`denoise=0.5`), в **2.5× быстрее** с точным масштабом `2.0×`.
  - Сохранены профили `Tessera B4p` (`tessera_lms`), `HQ5` (`tessera_lms_hq5`), режим **`--prompt-mode tile_safe`** против клонирования объектов на пустом фоне и классический **`Open H3 Regenerate 2K`** ([`docs/OPEN_H3_REGENERATE.md`](docs/OPEN_H3_REGENERATE.md)).
- **Замена персонажа и примерка одежды (`Character & Garment Swap`)** ([`knowledge_base/09_character_and_garment_swap/`](knowledge_base/09_character_and_garment_swap/SKILL.md), [`tools/char_swap_runner.py`](tools/char_swap_runner.py), [`tools/wearact_tryon.py`](tools/wearact_tryon.py), [`tela_flow/packs/char_swap/`](tela_flow/packs/char_swap/pack.py)):
  - Основной пресет **`OpenJutsu Grey Mannequin + base_25`** (`--replace-mode grey_mannequin --full-frame --detail-contrast -0.2`), запасной **`Viggle Remake FRO 0.98`**, а также `Preprocessor Map v1.0`, `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1` и `Base25 soft`.
  - Пресет примерки одежды **`WearAct-480p`**, новый пак `char_swap` + 4 шаблона в Flow и эндпоинт `/api/swap/systems` в Studio.
- **`SAM3 Floating-Mask Crop & Stitch v6` (`h3.sam3_refine`)** ([`tools/h3_sam3_crop_stitch.py`](tools/h3_sam3_crop_stitch.py), [`tela_flow/packs/sam3_refine/`](tela_flow/packs/sam3_refine/pack.py)):
  - Точечная доработка/замена персонажей и реквизита по трекинг-маске `0..N-1` с вычитанием перекрытий.
  - **Каузальная склейка сегментов (`causal_overlap_frames=9`)** + **анти-ореол `RUN B`** (`grow_shape=round`, `feather_mode=outward`, `diff_diffusion=on`, `mask_token_align=on`), опциональные `--crop-planner lp_tracked` и `--reverse-shot`, обязательный `*_mask_preview.mp4/.jpg` и автоподдержка **`H3-VAE-MT FP16`**.
  - **Гибридный пайплайн замены авто/объектов (`object_swap_openjutsu_hybrid_15s`):** единый проход 15s (`--full-frame --work-size 1344x576 --replace-mode grey_mannequin|flat_grey`) полностью убирает шов `f115→f116`, а для мелких дальних сегментов (`< 160 px`) применяется `--replace-mode flat_grey` + зум-кроп + `--reverse-shot-auto`, с финальным апскейлом и композитом на нативный фон (`--upscale-composite relayvsr_x2|seedvr2_7b_sharp`) и авто-паддингом `4k+1` в [`tools/relay_video.py`](tools/relay_video.py).
- **Апскейлер `RelayVSR ×2` по умолчанию и защита памяти Windows:**
  - `RelayVSR ×2` ([`tools/relay_video.py`](tools/relay_video.py)) — быстрый 4K пост-финишер (`color-fix=lab` по умолчанию для `SeedVR2 3B`/`7B Sharp`).
  - Во всех лаунчерах и воркерах зафиксированы **`TELA_VRAM_BUDGET=18gb`** и **`TELA_GPU_LIMIT=80`** для исключения WDDM swap-лагов на RTX 4090 (24 GB) без потери качества.
- **Stage 1 (Draft `#10`), `Motion_Repair 0.5`, `--audio-mask` и 3D-превиз:**
  - Базовый черновик `#10` (`turbo_8step_dynamic_cfg`), опциональный `Motion_Repair 0.5` (с предупреждением о сдвиге камеры), маска аудио `--audio-mask`, стандарт 3D-превиза `v4fl_marked` ([`docs/BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md)) и термоконтроль GPU ([`docs/STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md)).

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
| [`studio/`](studio/) | Веб-сервер FastAPI (`app.py`), UI (`static/index.html`), `/api/swap/systems`, очередь задач, термоконтроль и MCP-сервер |
| [`tela_flow/`](tela_flow/) | Нодовый редактор: **13 паков, 34 ноды, 32 шаблона**, компилятор графов, CLI и HTTP API |
| [`native/`](native/) | Исходный код C++20/CUDA движка `tela` (ядра, граф, сэмплер, квантование INT4/W4A8/NVFP4) |
| [`tools/`](tools/) | `Tessera HQ6/B4p`, `TaoMate RefVSR`, `SAM3 v6`, `char_swap_runner`, `wearact_tryon`, `RelayVSR`, `SeedVR2` и диагностика |
| [`knowledge_base/`](knowledge_base/) | База знаний скиллов-проектов (3D-превиз, анимация, Tessera & SAM3, Character & Garment Swap, Banodoco Hivemind) |
| [`docs/`](docs/) | Документация архитектуры, Flow, Regenerate 2K, блокинга и гайды по промптингу |
| [`skills/`](skills/) & [`.agents/`](.agents/) | Скиллы для ИИ-агентов (включая `banodoco-hivemind`) |
| [`studio_tests/`](studio_tests/) | Модульные тесты воркфлоу, Tessera, SAM3, Flow и Studio |

---

## Благодарности и лицензия

Движок инференса основан на [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela). Лицензия указана в [`LICENSE`](LICENSE).

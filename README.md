<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/tela-banner-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/tela-banner-light.png">
    <img alt="H3-Agentic-Studio — Tela Studio & Tela Flow for MiniMax-H3" src="docs/assets/tela-banner-dark.png" width="100%">
  </picture>
</p>

<h1 align="center">H3-Agentic-Studio</h1>

<p align="center">
  <b>Локальная агентная студия и нодовый редактор для MiniMax-H3 на базе нативного C++20/CUDA движка <code>tela</code> (v0.5.20)</b>
</p>

<p align="center">
  <a href="#интерфейсы"><b>Интерфейсы (Studio &amp; Flow)</b></a> ·
  <a href="#ключевые-возможности"><b>Возможности</b></a> ·
  <a href="#быстрый-старт"><b>Быстрый старт</b></a> ·
  <a href="#структура-репозитория"><b>Структура</b></a> ·
  <a href="docs/TELA_FLOW_AGENT_GUIDE.md"><b>Гайд Tela Flow</b></a> ·
  <a href="knowledge_base/INDEX.md"><b>База знаний</b></a>
</p>

---

**H3-Agentic-Studio** — это расширенная рабочая среда для генерации видео, аудио, замены персонажей и 16 MP изображений на семействе моделей **MiniMax-H3** (`Ref2VA`, `FL2VA`, `MiniMax-H3-Image`, `pi-H3`, `Viggle Remake`), построенная поверх высокопроизводительного C++20/CUDA движка [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela).

Проект объединяет три слоя работы:
1. **Tela Studio** — веб-интерфейс (режимы **Новичок** и **Профи**) с очередью задач, термоконтролем GPU и синхронным A/B-предпросмотром.
2. **Tela Flow** — нодовый редактор пайплайнов (`/flow`) с 11 паками, 27 нодами, 22 готовыми шаблонами, сухой валидацией (`plan`), кэшированием и встраиванием графа в метаданные MP4.
3. **Агентная инфраструктура и MCP** — [`studio/mcp_server.py`](studio/mcp_server.py), CLI [`tela_flow`](tela_flow/), база знаний проектных пайплайнов ([`knowledge_base/`](knowledge_base/INDEX.md)) и гайды по промптингу ([`docs/prompt_guides/`](docs/prompt_guides/)).

---

## Интерфейсы

### 1. Tela Studio — режим «Новичок» (Basic)
Пошаговый интерфейс для быстрой замены персонажа (`Ref2VA` / `Viggle`), генерации видео и фото с выбором стиля, пресетами и синхронизированным окном сравнения «Рядом / Шторка».

<p align="center">
  <img src="docs/assets/tela-studio-basic.png" alt="Tela Studio — режим Новичок (Basic)" width="100%">
</p>

### 2. Tela Studio — режим «Профи» (Pro)
Полный контроль над движком, чекпоинтами, мульти-референсами (`<Picture 1..9>`), форматами промптов (`Tela Краткая фраза` / `H3 Шестисекционный формат`), AI-помощником промптов, окнами MultiDiffusion, памятью и адаптерами (`RefMod`, `LoRA`, `ControlNet`).

<p align="center">
  <img src="docs/assets/tela-studio-pro.png" alt="Tela Studio — режим Профи (Pro)" width="100%">
</p>

### 3. Tela Flow — нодовый редактор (`/flow`)
Визуальный граф-редактор с библиотекой из **22 шаблонов** (включая двухпроходный `Open H3 Regenerate 2K`, `3D-превиз v4fl_marked`, `ControlNet Union 2.0`, `RelayVSR` / `SeedVR2` апскейл и A/B-сравнение веток), инспектором параметров, историей сессий и телеметрией `[tela:perf]`.

<p align="center">
  <img src="docs/assets/tela-flow.png" alt="Tela Flow — нодовый редактор графов" width="100%">
</p>

---

## Ключевые возможности

- **Двухпроходный пайплайн `Open H3 Regenerate 2K`** ([`docs/OPEN_H3_REGENERATE.md`](docs/OPEN_H3_REGENERATE.md)):
  - **Stage 1 (Draft `#10`):** `turbo_8step_dynamic_cfg` (`FL2VA INT8`, Turbo 8step 80%, 8 шагов Euler, Dynamic CFG `1.1`, Spark OFF, FP16 Ref VAE).
  - **Stage 2 (Regenerate 2K):** `IC hf8` (`Ref2VA INT8`, 8 шагов от σ `1.0`, Spark ON, CFG `1.0`), а также классический 5-шаговый режим со Spatial Tiles и якорными кадрами Tail.
- **3D-превиз и блокинг-анимация** ([`docs/BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md)):
  - Стандарт `v4fl_marked` (`1/4` Ref-VAE + `FL2VA` + `Turbo v4`), альтернативы `v4ref`, `base25` и пресеты Depth ControlNet **A–D** (`:prompt`).
- **Апскейлеры и пост-обработка:** встроенный 3D latent upscaler (`SelfLift`), `RelayVSR` (×2 / ×4) и `SeedVR2` (3B INT8).
- **Термоконтроль GPU и менеджер памяти** ([`docs/STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md)): автоматический duty-лимит температуры GPU, прогретый сервер (`warm_server.py`) и кэширование KV-префиксов Qwen3-VL.
- **Агентный MCP и REST API:**
  - HTTP API Tela Flow: `/api/flow/engine`, `/api/flow/catalog`, `/api/flow/plan`, `/api/flow/run`.
  - MCP-сервер Studio: [`studio/mcp_server.py`](studio/mcp_server.py).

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
- **Tela Studio (обычный интерфейс):**
  ```bat
  start_tela_studio.bat
  ```
- **Tela Flow (нодовый редактор `/flow`):**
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
| [`tela_flow/`](tela_flow/) | Нодовый редактор: 11 паков, 27 нод, 22 шаблона, компилятор графов, CLI и HTTP API |
| [`native/`](native/) | Исходный код C++20/CUDA движка `tela` (ядра, граф, сэмплер, квантование INT4/W4A8/NVFP4) |
| [`tools/`](tools/) | Воркфлоу `Open H3 Regenerate 2K`, адаптеры, скрипты апскейла (`RelayVSR`, `SeedVR2`) и диагностики |
| [`knowledge_base/`](knowledge_base/) | База знаний скиллов-проектов (3D-превиз, анимация, Banodoco Hivemind) |
| [`docs/`](docs/) | Документация архитектуры, Tela Flow, Regenerate 2K, блокинга и гайды по промптингу |
| [`skills/`](skills/) | Скиллы для ИИ-агентов |
| [`studio_tests/`](studio_tests/) | Модульные тесты воркфлоу и Studio |

---

## Благодарности и лицензия

Движок инференса основан на [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela). Лицензия указана в [`LICENSE`](LICENSE).

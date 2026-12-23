<h1 align="center">H3-Agentic-Studio</h1>

<p align="center">
  <b>Локальная кино-студия и агентный нодовый редактор для MiniMax-H3</b><br>
  Честный 2K без клонов и швов · Замена актёров, машин и одежды на 15&nbsp;секунд · Внедрение персонажей в живое видео · Одна RTX&nbsp;4090
</p>

<p align="center">
  <a href="#витрина"><b>Витрина</b></a> ·
  <a href="#возможности"><b>6 модулей</b></a> ·
  <a href="#видео-шоурил"><b>Видео-шоурил</b></a> ·
  <a href="#интерфейсы"><b>Интерфейсы</b></a> ·
  <a href="#быстрый-старт"><b>Быстрый старт</b></a> ·
  <a href="docs/TELA_FLOW_AGENT_GUIDE.md"><b>Гайд Flow</b></a> ·
  <a href="knowledge_base/INDEX.md"><b>База знаний (10 скиллов)</b></a>
</p>

<p align="center">
  <img src="docs/assets/showcase/hero_riviera_f48.jpg" alt="H3-Agentic-Studio — 2K Tessera HQ6 Showcase" width="100%">
  <br><sub><i>Кадр 2K (2688×1152) · Tessera HQ6 + Qwen3-VL AutoTileRefs + Draft LMS Enhance 1× + H3-VAE-MT FP16 · RTX 4090</i></sub>
</p>

| <div align="center">2688×1152</div> | <div align="center">100%</div> | <div align="center">362 / 362</div> | <div align="center">13 · 35 · 33</div> |
|:---:|:---:|:---:|:---:|
| Честный 2K в **Tessera HQ6**<br><sub>+23.7% резкость фасадов от LMS 1×</sub> | Убраны клоны на дальних планах<br><sub>Qwen3-VL AutoTileRefs · −5 мин</sub> | Кадров с точными склейками<br><sub>12/12 монтажных стыков на 15 сек</sub> | Паков · нод · готовых шаблонов<br><sub>в нодовом редакторе Flow</sub> |

---

## Витрина

Четыре реальных продакшн-кейса, собранных полностью локально на **одной RTX 4090 (24 GB)**:

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/hero_riviera_2k.jpg" width="100%" alt="2K Tessera HQ6 AutoTileRefs"><br>
      <b>2K Кино-пайплайн (`Tessera HQ6 + AutoTileRefs`)</b><br>
      <sub>Два героя, робот, встречный транспорт, ночь и отражения — 0 клонированных голов</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/card_ferrari_jump.jpg" width="100%" alt="OpenJutsu FlatGrey Ferrari Swap"><br>
      <b>Замена транспорта на 15&nbsp;сек (`FlatGrey + RelayVSR ×2`)</b><br>
      <sub>Классический кабриолет → алая Ferrari с прыжком, пылью и 98.3% родного фона</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="knowledge_base/09_character_and_garment_swap/examples/wearact_v3_overview.jpg" width="100%" alt="Universal Garment Try-On v3.2"><br>
      <b>Виртуальный гардероб (`Garment Try-On v3.2`)</b><br>
      <sub>Полное переодевание актёра на 6 склейках с сохранением лица, оружия и дыма</sub>
    </td>
    <td width="50%" align="center">
      <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/04_final_ambush_1_8s.jpg" width="100%" alt="Ref2VA Live Scene Injection"><br>
      <b>Внедрение в живое видео (`Ref2VA + Night Grade`)</b><br>
      <sub>3D-фигурка превращена в живую хоррор-засаду с контровым светом и V/H/S-глитчем</sub>
    </td>
  </tr>
</table>

---

## Возможности

### 01 · 2K-рефайнер нового поколения: `Tessera HQ6` + `AutoTileRefs` + `Draft LMS 1×`

Большие сцены с несколькими персонажами на 2K раньше страдали от «фантомных» копий героев на пустых тайлах и мягких деталей. Новая связка решает обе проблемы **автоматически**:

- **`AutoTileRefs` (`--tile-ref-filter auto`):** локальная `Qwen3-VL-8B` определяет, кто реально есть в каждом тайле, и передаёт модели **только нужные `<Picture N>`** с перенумерацией. Итог: **100% исчезновение клонов**, **−12.7%** чище худший шов и **−5.0 минут** времени (`40.9 → 36.0 мин`).
- **`Draft LMS Enhance 1×` (`auto`):** автоматический проход резкости перед 2K-апскейлом (и на одиночных черновиках). Даёт **`+40.6%` `lap_var`** в 1:1 и **`+6.8%` общий / `+8.5%` лицо / `+14.3%` дорога / `+23.7%` фасад** уже в готовом 2K.
- **`Tessera HQ6` (`tessera_lms_hq6`):** 5 шагов `σ=0.90→0`, `seam-overlap=96`, `2D_Conv_v1` (tier 3), автодекодер `H3-VAE-MT FP16`, Spark OFF. Для быстрых задач рядом — **`TaoMate RefVSR #452`** (**2.5× быстрее**, точный `2.0×`) и опциональный `--input-grain 6` для микрорельефа металла и камня.

| 150% зум встречного авто (`f112`): Baseline vs Tile-Safe vs AutoTileRefs | 200% зум 2K: Raw Draft vs Draft LMS 1× → Tessera HQ6 |
|:---:|:---:|
| <img src="docs/assets/showcase/tessera_auto_tile_refs_f112.jpg" width="100%" alt="AutoTileRefs removes cloned Bender head"> | <img src="docs/assets/showcase/tessera_lms_draft_200pct.jpg" width="100%" alt="Draft LMS 1x 200% zoom comparison"> |
| <sub><b>Сверху:</b> клон Бендера на крыше и в салоне. <b>Снизу:</b> чистое лицо водителя.</sub> | <sub>Лицо, шрифт `KÄRCHER`, ржавчина и отражения без звона и ореолов.</sub> |

▶ **Демо-видео:** [`demo_tessera_4way_autotilerefs.mp4` (1.8 MB)](docs/assets/demo_tessera_4way_autotilerefs.mp4) · [`demo_tessera_hq6.mp4` (1.7 MB)](docs/assets/demo_tessera_hq6.mp4) · [`demo_tessera_b4p.mp4` (8.9 MB)](docs/assets/demo_tessera_b4p.mp4)

---

### 02 · Замена персонажа и виртуальная примерка одежды (`15 сек · 362 кадра`)

Бенчмарк **12 систем** на тяжёлом VHS-клипе с перестрелкой и 6 монтажными склейками ([`knowledge_base/09_character_and_garment_swap/`](knowledge_base/09_character_and_garment_swap/SKILL.md)):

- **`Universal Garment Try-On v3.2`** (`tools/garment_tryon_hybrid.py`, пресет `wearact_openjutsu_hybrid`): чистый фон референса, поплановый `SAM3`, **бесшовный сглаженный серый манекен** (без `CLAHE/DoG` и с нативным `--canvas`), криволинейная посадка воротника, `WearAct`-якорь и **2-проходный авто-ремонт Stage 5.5**. Итог: **`0/305 low_sat`**, **`0` флагов `20f`**, **`f063 mad 15.67 → 21.69`**, ни одного потерянного кадра на `0:02`.
- **`OpenJutsu Grey Mannequin + base_25`** (`tools/char_swap_runner.py`): эталон замены актёра на длинном многосклеечном видео — **`12/12` склеек** один-в-один, без швов и ореола.
- **Быстрые и нишевые пресеты:** **`WearAct-480p`** (примерка одежды за **`58.8 с`**), **`Viggle Remake FRO 0.98`** (`≤124f`, `DiT 28.6 с`), **`Preprocessor Map v1.0`** (выбор конкретного актёра из нескольких в кадре), `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1`.

| Прорыв `v3.2` на `0:02` (SRC vs v3.1 vs v3.2): каждый кадр переодет | Сводная матрица систем замены персонажа (15s / 362f) |
|:---:|:---:|
| <img src="knowledge_base/09_character_and_garment_swap/examples/wearact_v32_02s_fix.jpg" width="100%" alt="WearAct v3.1 vs v3.2 02s fix"> | <img src="knowledge_base/09_character_and_garment_swap/examples/01_full15s_all_systems_matrix.jpg" width="100%" alt="All 15s character swap systems matrix"> |
| <sub><b>v3.1:</b> старая чёрная куртка на `f048–f105`. <b>v3.2:</b> полный изумрудный камзол.</sub> | <sub>Прямое покадровое сравнение всех проверенных методов.</sub> |

▶ **Демо-видео:** [`demo_wearact_v32_3panel.mp4` (7.8 MB)](docs/assets/demo_wearact_v32_3panel.mp4) · [`demo_char_swap_grey_mannequin.mp4` (6.8 MB)](docs/assets/demo_char_swap_grey_mannequin.mp4) · [`demo_wearact_3panel.mp4` (6.8 MB)](docs/assets/demo_wearact_3panel.mp4)

---

### 03 · Гибридная замена транспорта и крупных объектов (`FlatGrey + RelayVSR ×2`)

Когда объект занимает весь кадр или уезжает вдаль за 15 секунд — единый шаблон **`object_swap_openjutsu_hybrid_15s`** держит форму, цвет и масштаб без единого шва:

- **Единый проход 15s (`1344×576`):** убирает стык `f115→f116` (`car_mad = 24.40`, плавнее исходника `25.58`).
- **`FlatGrey` + зум-кроп + `--reverse-shot-auto`:** для мелких дальних планов (`<160 px`) убирает протечку белого хрома и повышает резкость **`×2.83`**.
- **Композит `RelayVSR ×2` (дефолт, `103.9 с`) / `SeedVR2-7B-Sharp`:** резкость объекта **`×2.61`** к Lanczos при **`98.3%`** родного фона и авто-паддинге `4k+1`.

| `ORIG` vs `Lanczos` vs `RelayVSR RAW` vs `FINAL_BEST` (2688×1152) | `RelayVSR ×2` vs `SeedVR2-7B-Sharp` |
|:---:|:---:|
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/29_openjutsu_car_final_best_relayvsr.jpg" width="100%" alt="OpenJutsu Car Final Best RelayVSR"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/30_openjutsu_car_relay_vs_seedvr2_7b.jpg" width="100%" alt="RelayVSR vs SeedVR2-7B-Sharp"> |
| <sub>Крупный план, прыжок, пыль, проезд за поршнем и финал `f359`.</sub> | <sub>Быстрый дефолт (`104 с`) против hero-апскейла (`+25%` резкость).</sub> |

▶ **Демо-видео:** [`demo_openjutsu_car_hybrid.mp4` (11.1 MB)](docs/assets/demo_openjutsu_car_hybrid.mp4)

---

### 04 · Точечная правка по плавающей маске (`SAM3 v6`)

Исправление лица, руки, флага или детали внутри готового 2K-ролика без пересчёта сцены ([`tools/h3_sam3_crop_stitch.py`](tools/h3_sam3_crop_stitch.py)):

- **Каузальный overlap `9` кадров:** нулевые скачки формы и масштаба на стыках сегментов (`f115→f116`: `50.52 → 26.73`).
- **Анти-ореол `RUN B` по умолчанию:** круглая дилатация, `feather_mode=outward`, `diff_diffusion=on`, `mask_token_align=on` — **`−79.1%`** тёплого ореола на солнечных контурах.
- **Контроль на каждом запуске:** опциональные `--crop-planner lp_tracked` (0 вылетов) и `--reverse-shot` (**`+28.4%`** резкости); обязательное превью рабочей маски **`Видео / Маска / ↗ MP4`** прямо на ноде Flow.

| До и после локального рефайна `SAM3` | Анти-ореол: `RUN B` tight stitch |
|:---:|:---:|
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/05_sam3_sofia_before_after.jpg" width="100%" alt="SAM3 Sofia Before and After"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/21_sam3_v5_halo_tight_stitch_fix.jpg" width="100%" alt="SAM3 halo tight stitch fix"> |

▶ **Демо-видео:** [`demo_sam3_car_replace.mp4` (11.1 MB)](docs/assets/demo_sam3_car_replace.mp4)

---

### 05 · Внедрение персонажа в живое видео + ночной грейд и V/H/S-глитч (`Ref2VA`)

Новый скилл **[`10_ref2va_scene_injection_and_glitch`](knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md)** добавляет нового героя/монстра в пустую область живой съёмки **без маски**:

- Физический взрыв листвы, контровой свет фонарей, дульные вспышки, тряска камеры и новый саундскейп (`--audio generate`).
- Автоматический CPU-постпроход (`night_grade_and_glitch.py`, `10–15 с`): снимает студийный глянец 3D-рефа (`sat 61.2 → 24.6`), добавляет `ISO-6400` зерно, галяцию и реалистичный **многоступенчатый V/H/S-глитч** с сохранением криков.

| Сырой `Ref2VA` vs Ночной кино-грейд (`ISO-6400` + дымка) | Многоступенчатый срыв сигнала (вместо плоских заливок H3) |
|:---:|:---:|
| <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/08_raw_vs_graded_3_0s.jpg" width="100%" alt="Ref2VA raw vs night-graded horror frame"> | <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/06_glitch_impact_4_12s.jpg" width="100%" alt="Realistic VHS signal collapse glitch"> |

▶ **Демо-видео (3-в-1: Исходник | RAW H3 | Финал):** [`demo_ref2va_ambush_3way.mp4` (4.4 MB)](docs/assets/demo_ref2va_ambush_3way.mp4)

---

### 06 · Восстановление 1× (`LMS Restore`), 3D-превиз и стабильная работа на RTX 4090

- **3 пресета 1× резкости** ([`tools/h3_lms_restore.py`](tools/h3_lms_restore.py), Flow `lms_author_restore_1x`): `ours_taomate_ref` (дефолт, **`+40.6% lap_var`**), `author_lms` (**`+38.4%`**, сохраняет вспышки и цвет: `ΔE76 = 5.45`), `author_lms_13` (**`+54.6%`**).
- **3D-превиз и блокинг** ([`docs/BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md)): стандарт `v4fl_marked` (`1/4` Ref-VAE) и Depth ControlNet **A–D** (`:prompt`).
- **Аудио, термоконтроль и память:** выборочная перегенерация аудио `--audio-mask`, автоматический лимит температуры GPU ([`docs/STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md)), фиксация `TELA_VRAM_BUDGET=18gb` и `TELA_GPU_LIMIT=80` против WDDM swap-лагов на 24 GB.

<p align="center">
  <img src="docs/assets/showcase/lms_1x_author_vs_ours.jpg" width="100%" alt="LMS 1x Restore author presets vs ours">
  <br><sub><i>1× LMS Restore: резкость оружия, одежды и сохранение зелёной вспышки (строка `f115`).</i></sub>
</p>

---

## Видео-шоурил

<details open>
<summary><b>Смотреть демо прямо на GitHub (раскройте или кликните по ссылкам выше)</b></summary>

**1 · Tessera HQ6 — 4-Way: Baseline vs Tile-Safe vs AutoTileRefs vs MicroGrain**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_tessera_4way_autotilerefs.mp4

**2 · Universal Garment Try-On v3.2 — SRC vs v3.1 vs v3.2 (3-Panel)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_wearact_v32_3panel.mp4

**3 · OpenJutsu 15s + FlatGrey + RelayVSR ×2 (Ferrari Swap, 2688×1152)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_openjutsu_car_hybrid.mp4

**4 · Ref2VA Scene Injection + Night Grade + VHS Glitch (3-Way)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_ref2va_ambush_3way.mp4

**5 · OpenJutsu Grey Mannequin + base_25 (Character Swap, 15s)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_char_swap_grey_mannequin.mp4

</details>

---

## Интерфейсы

Один бэкенд — **три способа работы**: для быстрого старта, тонкой ручной режиссуры и автономных ИИ-агентов.

| Studio · Режим «Новичок» (`/`) | Studio · Режим «Профи» (`/`) |
|:---:|:---:|
| <img src="docs/assets/tela-studio-basic.png" width="100%" alt="Studio Basic Mode"> | <img src="docs/assets/tela-studio-pro.png" width="100%" alt="Studio Pro Mode"> |
| <sub>Пошаговая замена, пресеты стилей, A/B-шторка, автолимит GPU.</sub> | <sub>Мульти-референсы, `H3` 6-секционный промпт, `RefMod`, `ControlNet`, AI-помощник.</sub> |

### Flow · Нодовый редактор (`/flow`) — 13 паков · 35 нод · 33 шаблона
<p align="center">
  <img src="docs/assets/tela-flow.png" width="100%" alt="Flow Node Editor">
  <br><sub>Сухая валидация (`plan`), кэш этапов, плеер `Видео / Маска` на ноде, телеметрия `[tela:perf]`, авто-встраивание графа в метаданные MP4 и полный REST API `/api/flow/*` + MCP (`studio/mcp_server.py`).</sub>
</p>

---

## Быстрый старт

**Требования:** Windows 10/11 x64 · NVIDIA GPU (рекомендуется RTX 3090 / 4090 / Blackwell; поддерживается стриминг от 6 GB) · Python 3.10+ · собранный `bin/tela.exe` и веса MiniMax-H3 (по умолчанию на `V:\Tela_Models`).

```powershell
# 1. Зависимости Python
pip install -r studio_requirements.txt

# 2. Проверка среды (без загрузки GPU)
check_doctor.bat

# 3. Запуск нужного интерфейса
start_tela_studio.bat   # Веб-студия (/)
start_tela_flow.bat     # Нодовый редактор (/flow)
```

> **Чистая гигиена репозитория:** персональный конфиг (`studio_config.json`), веса (`*.safetensors`), бинарники (`bin/`, `_build/`, `lib/`) и рабочие кэши (`work/`, `_tmp/`) исключены через `.gitignore`. Все временные файлы и сессии лаунчеры по умолчанию выносят на `V:\`.

---

## Структура и База знаний

| Раздел | Что внутри |
|---|---|
| [`studio/`](studio/) | FastAPI-сервер, UI «Новичок / Профи», `/api/swap/systems`, `/api/generate/wearact`, термоконтроль и **MCP-сервер** |
| [`tela_flow/`](tela_flow/) | Нодовый редактор (**13 паков · 35 нод · 33 шаблона**), компилятор, CLI и REST API |
| [`tools/`](tools/) | `h3_tessera_refine.py`, `h3_lms_restore.py`, `garment_tryon_hybrid.py`, `h3_sam3_crop_stitch.py`, `char_swap_runner.py`, `wearact_tryon.py`, `relay_video.py` |
| [`native/`](native/) | Исходный код C++20/CUDA движка (`INT4` / `W4A8` / `NVFP4`, Spark, `H3-VAE-MT`) |
| [`knowledge_base/`](knowledge_base/INDEX.md) | **10 проектных скиллов** с PDF-книгами, промптами, логами и сравнениями (`01` 3D-превиз → `07` Banodoco Hivemind → `08` Tessera & SAM3 → `09` Character & Garment Swap → `10` Ref2VA Injection & Glitch) |
| [`docs/`](docs/) | [`TELA_FLOW_AGENT_GUIDE.md`](docs/TELA_FLOW_AGENT_GUIDE.md) · [`OPEN_H3_REGENERATE.md`](docs/OPEN_H3_REGENERATE.md) · [`BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md) · [`STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md) · [`prompt_guides/`](docs/prompt_guides/) |
| [`studio_tests/`](studio_tests/) | Модульные тесты воркфлоу, Tessera, LMS Restore, SAM3, Flow и MCP |

---

## Лицензия и благодарности

Нативное ядро инференса основано на [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela). Условия лицензии — в [`LICENSE`](LICENSE).

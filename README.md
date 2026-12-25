<h1 align="center">H3-Agentic-Studio</h1>

<p align="center">
  <b>Локальная кино-студия и агентный нодовый редактор для MiniMax-H3</b><br>
  Честный 2K без клонов · Устранение смаза 1-4-4-4 · Перенос боёв и мизансцен через манекены · Замена актёров, авто и одежды · Одна RTX&nbsp;4090
</p>

<p align="center">
  <a href="#витрина"><b>Витрина</b></a> ·
  <a href="#возможности"><b>8 модулей</b></a> ·
  <a href="#видео-шоурил"><b>Видео-шоурил</b></a> ·
  <a href="#интерфейсы"><b>Интерфейсы</b></a> ·
  <a href="#быстрый-старт"><b>Быстрый старт</b></a> ·
  <a href="docs/TELA_FLOW_AGENT_GUIDE.md"><b>Гайд Flow</b></a> ·
  <a href="knowledge_base/INDEX.md"><b>База знаний (12 скиллов)</b></a>
</p>

<p align="center">
  <img src="docs/assets/showcase/hero_riviera_f48.jpg" alt="H3-Agentic-Studio — 2K Tessera HQ6 Showcase" width="100%">
  <br><sub><i>Кадр 2K (2688×1152) · Tessera HQ6 + Qwen3-VL AutoTileRefs + Draft LMS Enhance 1× + H3-VAE-MT FP16 · RTX 4090</i></sub>
</p>

| <div align="center">2688×1152</div> | <div align="center">28.9 мин / 15 с</div> | <div align="center">+23.6%</div> | <div align="center">15 · 41 · 41</div> |
|:---:|:---:|:---:|:---:|
| Честный 2K в **Tessera HQ6**<br><sub>0 клонов · +23.7% фасад от LMS 1×</sub> | Дефолт **`(Draft)+(LMS Chrono)`**<br><sub>1 проход · `ghost #1` · `ramp_res #1`</sub> | **HQ `Chrono + (LMS Chrono)`**<br><sub>`ten_all #1` · читаемый `R A 125`</sub> | Паков · нод · готовых шаблонов<br><sub>в нодовом редакторе Flow</sub> |

---

## Витрина

Шесть реальных продакшн-кейсов, собранных полностью локально на **одной RTX 4090 (24 GB)**:

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/hero_riviera_2k.jpg" width="100%" alt="2K Tessera HQ6 AutoTileRefs"><br>
      <b>2K Кино-пайплайн (`Tessera HQ6 + AutoTileRefs`)</b><br>
      <sub>Два героя, робот, встречный транспорт, ночь и отражения — 0 клонированных голов</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/card_fight_2d.jpg" width="100%" alt="Mannequin Master 2D Fight Motion Lock"><br>
      <b>Бой 2D с точным монтажом (`Mannequin Master v2.3`)</b><br>
      <sub>Живое кунг-фу → 2D-анимация: 5/5 склеек (`0f` дрейфа) и чёткая сетка `5+17k`</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/card_ferrari_jump.jpg" width="100%" alt="OpenJutsu FlatGrey Ferrari Swap"><br>
      <b>Замена транспорта на 15&nbsp;сек (`FlatGrey + RelayVSR ×2`)</b><br>
      <sub>Классический кабриолет → алая Ferrari с прыжком, пылью и 98.3% родного фона</sub>
    </td>
    <td width="50%" align="center">
      <img src="knowledge_base/09_character_and_garment_swap/examples/wearact_v3_overview.jpg" width="100%" alt="Universal Garment Try-On v3.2"><br>
      <b>Виртуальный гардероб (`Garment Try-On v3.2`)</b><br>
      <sub>Полное переодевание актёра на 6 склейках с сохранением лица, оружия и дыма</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/04_final_ambush_1_8s.jpg" width="100%" alt="Ref2VA Live Scene Injection"><br>
      <b>Внедрение в живое видео (`Ref2VA + Night Grade`)</b><br>
      <sub>3D-фигурка превращена в живую хоррор-засаду с контровым светом и V/H/S-глитчем</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/showcase/card_cliff_jump_lms_chrono_hq.jpg" width="100%" alt="Temporal Upscale Chrono + LMS Chrono HQ"><br>
      <b>Темпоральный апскейл `LMS Chrono` (`v2.1`, 15&nbsp;сек)</b><br>
      <sub>Прыжок со скалы без смаза: **`+23.6% ten_all`**, `ghost #1` и живая отдача рампы</sub>
    </td>
  </tr>
</table>

---

## Возможности

### 01 · Перенос боёв и мизансцен: `Mannequin Master v2.3` (`#11`)

Перевод живых многосклеечных сцен (2–3 актёра) в чистые цветные матовые манекены (`RED / WHITE / BLUE`) на хромакее `#00B140` с последующей генерацией новой 2D- или 3D-сцены ([`knowledge_base/11_mannequin_master/`](knowledge_base/11_mannequin_master/SKILL.md), [`tools/mannequin_master.py`](tools/mannequin_master.py)):

- **Автоматическая защита сетки `5 + 17k`:** устраняет двойную ловушку `round_up_frames` и тихого усечения `--ref` (`clip_frames`) через `tpad + apad + trim` — **0 потерянных кадров** и **5/5 точных склеек (`0f` сдвига)** на 15-секундном бое.
- **3 режима Pass 2:**
  - **Свободная анимация (`D1`):** прямой `672×384` исходник (`FL2VA + Turbo v4`, `~16 мин`), максимум мульт-пластики.
  - **Выразительная с точным монтажом (`A1 + C1w / C4w`):** поплановые манекены `1344×768` + `weak_reference`.
  - **Точная хореография (`1Б + LMS` / `1А` / `3-C1` / `3-C4`):** `1Б + LMS` (`Ref2VA base_25`, `mot_r = 0.735`) — №1 по 2D-стилю и фону; `1А` (`28 мин`, `lap_var = 499.9`) — лучший быстрый; `3-C1` — для перерисовки реквизита.
- **Интеграция везде:** Flow-пак `mannequin_master`, карточка Studio и REST API `/api/mannequin/*`.

| Манекены `#00B140` на многосклеечном клипе (`15s`) | 9-строчная матрица удержания движения в бою (`005_fight_motion_lock_ab`) |
|:---:|:---:|
| <img src="knowledge_base/11_mannequin_master/examples/01_mannequin_compare.jpg" width="100%" alt="Mannequin Master chroma key compare"> | <img src="knowledge_base/11_mannequin_master/examples/19_fight_lock_master_9row.jpg" width="100%" alt="Fight Motion Lock 9-row matrix"> |
| <sub>BT.709 `fix_red`, YOLO precolor, RVM `swap_matrix` и сохранение дыма.</sub> | <sub>`SRC` → манекены `A1` → `1А`, `1Б + LMS`, `V2 ControlNet`, `V3 C1/C4`.</sub> |

▶ **Демо-видео (сетка 3×2 всех вариантов боя):** [`demo_mannequin_fight_grid.mp4` (6.8 MB)](docs/assets/demo_mannequin_fight_grid.mp4)

---

### 02 · Темпоральный апскейл без ComfyUI: `LMS Chrono` & `Chrono Trigger v3` (`#12 v2.1`)

Причинный 3D Video-VAE MiniMax-H3 сжимает 4 кадра в один латент (`1-4-4-4`), размывая быстрые удары, прыжки, флаги и вибрацию рампы. Новый автономный пакет **`v2.1`** ([`knowledge_base/12_temporal_desmear/`](knowledge_base/12_temporal_desmear/SKILL.md), [`tools/temporal_desmear_runner.py`](tools/temporal_desmear_runner.py), [`.agents/skills/temporal-desmear/`](.agents/skills/temporal-desmear/SKILL.md)) решает задачу **до 2K-апскейла** — без переупаковки в 4 к./токен:

| Режим (`--draft-temporal-upscale`) | Время (`15 с`) | `lap_all` | `ten_all` | `ghost` ↓ | `ramp_res` | Лицензия / роль |
|---|---:|---:|---:|---:|---:|---|
| **★ Дефолт: `(Черновик) + (LMS Chrono)`** | **`28.9 мин`** | `+5.21%` | `+14.23%` | **`0.3347 (#1)`** | **`4.799 (#1)`** | Коммерч. · **1 проход** *(−11.5 мин)* |
| **★ HQ: `Хроно + (LMS Chrono)`** | **`56.5 мин`** | **`+16.61% (#1)`** | **`+23.56% (#1)`** | `0.3363` | `4.403` | Коммерч. · **2 прохода** · `R A 125` |
| `Chrono Trigger v3` *(сырой)* | `27.6 мин` | `+5.58%` | `+10.58%` | `0.3362` | `4.578` | Коммерч. · QA `9.3/10` |
| Быстрый **`LMS 1×`** *(спокойные сцены)* | **`12.8 мин`** | — | — | — | — | Коммерч. · без растяжения |

- **Почему работает:** `Chrono 1×–4×` (`362 → 1042f`) выполняется **внутри** прохода `LMS` (`h3_lms_restore.py --chrono-trigger`, `TaoMate 1.0 + LMS 0.85 + ReTime 0.40 + H3-VAE-MT FP16`), поэтому резкость и `2–4f` отдача рампы не гасятся.
- **Альтернативы (вручную под задачу):** **`HyRo34 V3`** (`~6–9 мин`, **`CC BY-NC 4.0`** некоммерч., `psnr_static 50.6 dB`), **`MAINodes De-RoPE`** (`~6–8 мин`, коммерч., макс. искры, `ΔE 10–12`), **`Alex240z ReTime 1-1-1-1`** (MIT, эталон плоской 2D-анимации, `h3_1_5mp` `×2`).
- **Интеграция:** Flow (`15/41/41`: `desmear.chrono_trigger` + чекбокс `chrono_trigger` на `upscale.lms_restore` + 3 шаблона `temporal_upscale_chrono_*`), вкладка Video и карточка **Skill #12** в Studio (`/api/temporal-desmear/*`), а также [пособие выбора `AGENT_DECISION_PLAYBOOK.md`](knowledge_base/12_temporal_desmear/guides/AGENT_DECISION_PLAYBOOK.md).

| 4-вариантная абляция (`f48/f86/f174/f337`): `R A 125`, искры и `KÄRCHER` | Контроль тряски деревянной рампы (`f237..f245`) |
|:---:|:---:|
| <img src="knowledge_base/12_temporal_desmear/examples/09_cliff_jump_lms_chrono_ablation.jpg" width="100%" alt="LMS Chrono 4-variant crop ablation"> | <img src="knowledge_base/12_temporal_desmear/examples/10_cliff_jump_ramp_shake_strip.jpg" width="100%" alt="Cliff jump ramp recoil strip"> |
| <sub><b>3-я строка (`HQ`):</b> читаемый номер `R A / 125`, яркие искры и чёткий `KÄRCHER`.</sub> | <sub>Живая `2–4f` отдача рампы сохранена вместо размытия обычного `LMS 1×`.</sub> |

| Поперечный флаг (`L_raw`): чёткие клетки и древко | 2D-анимация: карман комбинезона и контуры (`f47/f61`) |
|:---:|:---:|
| <img src="knowledge_base/12_temporal_desmear/examples/07_L_raw_peaks.jpg" width="100%" alt="Temporal Desmear waving flag peaks"> | <img src="knowledge_base/12_temporal_desmear/examples/03_D_raw_peaks.jpg" width="100%" alt="Temporal Desmear 2D animation peaks"> |

▶ **Демо-видео:** [`demo_lms_chrono_4way.mp4` (7.5 MB)](docs/assets/demo_lms_chrono_4way.mp4) · [`demo_lms_chrono_hq_cliff.mp4` (6.7 MB)](docs/assets/demo_lms_chrono_hq_cliff.mp4) · [`demo_temporal_desmear_flag.mp4` (3.7 MB)](docs/assets/demo_temporal_desmear_flag.mp4) · [`demo_temporal_desmear_2d.mp4` (2.1 MB)](docs/assets/demo_temporal_desmear_2d.mp4) · [`demo_temporal_desmear_real.mp4` (1.4 MB)](docs/assets/demo_temporal_desmear_real.mp4)

---

### 03 · 2K-рефайнер нового поколения: `Tessera HQ6` + `AutoTileRefs` + `LMS 1×`

- **`AutoTileRefs` (`--tile-ref-filter auto`):** локальная `Qwen3-VL-8B` определяет, кто реально есть в каждом тайле, и передаёт модели **только нужные `<Picture N>`**. Итог: **100% исчезновение клонов**, **−12.7%** чище худший шов и **−5.0 минут** времени (`40.9 → 36.0 мин`).
- **`Draft LMS Enhance 1×` (обновлён `2026-12-24`):** теперь по умолчанию берёт **реальное аудио из входного видео (`--audio-mode auto`)** и поддерживает стилевые пресеты **`--prompt-preset`** (`author_photo`, `cartoon_2d`, `stylized_3d`, `neutral_preserve`, `preserve_dialogue`, `custom`) — полностью чинит паразитные открывания рта на анимации (`f110/f128/f290`, `face_l1 16.58 → 15.43`). В 2K даёт **`+6.8%` общий / `+8.5%` лицо / `+14.3%` дорога / `+23.7%` фасад**.
- **`Tessera HQ6` (`tessera_lms_hq6`):** 5 шагов `σ=0.90→0`, `seam-overlap=96`, `2D_Conv_v1` (tier 3), автодекодер `H3-VAE-MT FP16`, Spark OFF, опц. `--input-grain 6` для микрорельефа металла и камня (плюс архив 8-вариантного теста `examples/31..34_*.jpg`). Рядом — быстрый **`TaoMate RefVSR #452`** (**2.5× быстрее**).

| 150% зум встречного авто (`f112`): Baseline vs AutoTileRefs | 200% зум 2K: Raw Draft vs Draft LMS 1× → Tessera HQ6 |
|:---:|:---:|
| <img src="docs/assets/showcase/tessera_auto_tile_refs_f112.jpg" width="100%" alt="AutoTileRefs removes cloned Bender head"> | <img src="docs/assets/showcase/tessera_lms_draft_200pct.jpg" width="100%" alt="Draft LMS 1x 200% zoom comparison"> |

▶ **Демо-видео:** [`demo_tessera_4way_autotilerefs.mp4` (1.8 MB)](docs/assets/demo_tessera_4way_autotilerefs.mp4) · [`demo_tessera_hq6.mp4` (1.7 MB)](docs/assets/demo_tessera_hq6.mp4) · [`demo_tessera_b4p.mp4` (8.9 MB)](docs/assets/demo_tessera_b4p.mp4)

---

### 04 · Замена персонажа и виртуальная примерка одежды (`15 сек · 362 кадра`)

Бенчмарк **12 систем** на тяжёлом VHS-клипе с перестрелкой и 6 монтажными склейками ([`knowledge_base/09_character_and_garment_swap/`](knowledge_base/09_character_and_garment_swap/SKILL.md)):

- **`Universal Garment Try-On v3.2`** (`tools/garment_tryon_hybrid.py`, пресет `wearact_openjutsu_hybrid`): чистый фон референса, поплановый `SAM3`, **бесшовный сглаженный серый манекен** (без `CLAHE/DoG`, нативный `--canvas`), криволинейная посадка воротника, `WearAct`-якорь и **2-проходный авто-ремонт Stage 5.5** — **`0/305 low_sat`**, **`0` флагов `20f`**.
- **`OpenJutsu Grey Mannequin + base_25`** (`tools/char_swap_runner.py`): эталон замены актёра на длинном многосклеечном видео — **`12/12` склеек** один-в-один.
- **Быстрые и нишевые пресеты:** **`WearAct-480p`** (`58.8 с`), **`Viggle Remake FRO 0.98`** (`≤124f`, `DiT 28.6 с`), **`Preprocessor Map v1.0`** (выбор конкретного актёра из нескольких в кадре), `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1`.

| Прорыв `v3.2` на `0:02` (SRC vs v3.1 vs v3.2) | Сводная матрица систем замены персонажа (15s / 362f) |
|:---:|:---:|
| <img src="knowledge_base/09_character_and_garment_swap/examples/wearact_v32_02s_fix.jpg" width="100%" alt="WearAct v3.1 vs v3.2 02s fix"> | <img src="knowledge_base/09_character_and_garment_swap/examples/01_full15s_all_systems_matrix.jpg" width="100%" alt="All 15s character swap systems matrix"> |

▶ **Демо-видео:** [`demo_wearact_v32_3panel.mp4` (7.8 MB)](docs/assets/demo_wearact_v32_3panel.mp4) · [`demo_char_swap_grey_mannequin.mp4` (6.8 MB)](docs/assets/demo_char_swap_grey_mannequin.mp4) · [`demo_wearact_3panel.mp4` (6.8 MB)](docs/assets/demo_wearact_3panel.mp4)

---

### 05 · Гибридная замена транспорта и крупных объектов (`FlatGrey + RelayVSR ×2`)

- **Единый проход 15s (`1344×576`):** убирает стык `f115→f116` (`car_mad = 24.40`, плавнее исходника `25.58`).
- **`FlatGrey` + зум-кроп + `--reverse-shot-auto`:** для мелких дальних планов (`<160 px`) убирает протечку белого хрома и повышает резкость **`×2.83`**.
- **Композит `RelayVSR ×2` (дефолт, `103.9 с`) / `SeedVR2-7B-Sharp`:** резкость объекта **`×2.61`** к Lanczos при **`98.3%`** родного фона и авто-паддинге `4k+1`.

| `ORIG` vs `Lanczos` vs `RelayVSR RAW` vs `FINAL_BEST` (2688×1152) | `RelayVSR ×2` vs `SeedVR2-7B-Sharp` |
|:---:|:---:|
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/29_openjutsu_car_final_best_relayvsr.jpg" width="100%" alt="OpenJutsu Car Final Best RelayVSR"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/30_openjutsu_car_relay_vs_seedvr2_7b.jpg" width="100%" alt="RelayVSR vs SeedVR2-7B-Sharp"> |

▶ **Демо-видео:** [`demo_openjutsu_car_hybrid.mp4` (11.1 MB)](docs/assets/demo_openjutsu_car_hybrid.mp4)

---

### 06 · Точечная правка по плавающей маске (`SAM3 v6`)

- **Каузальный overlap `9` кадров:** нулевые скачки формы и масштаба на стыках сегментов (`f115→f116`: `50.52 → 26.73`).
- **Анти-ореол `RUN B` по умолчанию:** круглая дилатация, `feather_mode=outward`, `diff_diffusion=on`, `mask_token_align=on` — **`−79.1%`** тёплого ореола на солнечных контурах.
- **Аудио из входного видео + стиль промпта (`auto`):** синхронизация с дорожкой ролика (включая `areverse` для `--reverse-shot`), `--crop-planner lp_tracked` и превью рабочей маски **`Видео / Маска / ↗ MP4`** прямо на ноде Flow.

| До и после локального рефайна `SAM3` | Анти-ореол: `RUN B` tight stitch |
|:---:|:---:|
| <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/05_sam3_sofia_before_after.jpg" width="100%" alt="SAM3 Sofia Before and After"> | <img src="knowledge_base/08_tessera_and_sam3_refinement/examples/21_sam3_v5_halo_tight_stitch_fix.jpg" width="100%" alt="SAM3 halo tight stitch fix"> |

▶ **Демо-видео:** [`demo_sam3_car_replace.mp4` (11.1 MB)](docs/assets/demo_sam3_car_replace.mp4)

---

### 07 · Внедрение персонажа в живое видео + ночной грейд и V/H/S-глитч (`#10`)

- Безмасковое внедрение героя/монстра в пустую область живой съёмки ([`knowledge_base/10_ref2va_scene_injection_and_glitch/`](knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md)): взрыв листвы, контровой свет фонарей, дульные вспышки и новый саундскейп (`--audio generate`).
- CPU-постпроход (`night_grade_and_glitch.py`, `10–15 с`): снимает студийный глянец (`sat 61.2 → 24.6`), добавляет `ISO-6400` зерно, галяцию и многоступенчатый **V/H/S-глитч** с сохранением криков.

| Сырой `Ref2VA` vs Ночной кино-грейд (`ISO-6400` + дымка) | Многоступенчатый срыв сигнала (вместо плоских заливок H3) |
|:---:|:---:|
| <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/08_raw_vs_graded_3_0s.jpg" width="100%" alt="Ref2VA raw vs night-graded horror frame"> | <img src="knowledge_base/10_ref2va_scene_injection_and_glitch/examples/06_glitch_impact_4_12s.jpg" width="100%" alt="Realistic VHS signal collapse glitch"> |

▶ **Демо-видео (3-в-1):** [`demo_ref2va_ambush_3way.mp4` (4.4 MB)](docs/assets/demo_ref2va_ambush_3way.mp4)

---

### 08 · Нативные покадровые кривые `RefMod` (C++), `LMS Restore 1×` и защита 24 GB

- **Нативный флаг `--refmod-curve` в C++** ([`native/src/models/h3/refmod.cpp`](native/src/models/h3/refmod.cpp), [`native/src/engine/options.cpp`](native/src/engine/options.cpp), [`tools/refmod_curve.py`](tools/refmod_curve.py)): управление силой `RefMod` по кадрам (`<direction>:<shape>[:<0..1>]` или `flat|fade_in|fade_out|bump|dip|none`, без перекодирования тензоров через VAE) + CPU-тесты [`native/tests/cpu/model_refmod.cpp`](native/tests/cpu/model_refmod.cpp).
- **3 пресета 1× резкости** ([`tools/h3_lms_restore.py`](tools/h3_lms_restore.py)): `ours_taomate_ref` (**`+40.6% lap_var`**), `author_lms` (**`+38.4%`**, сохраняет вспышки и цвет: `ΔE76 = 5.45`), `author_lms_13` (**`+54.6%`**).
- **3D-превиз, аудио и термоконтроль:** стандарт `v4fl_marked` (`1/4` Ref-VAE), `--audio-mask`, автоматический лимит температуры GPU ([`docs/STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md)), фиксация `TELA_VRAM_BUDGET=18gb` и `TELA_GPU_LIMIT=80`.

<p align="center">
  <img src="docs/assets/showcase/lms_1x_author_vs_ours.jpg" width="100%" alt="LMS 1x Restore author presets vs ours">
  <br><sub><i>1× LMS Restore: резкость оружия, одежды и сохранение зелёной вспышки (строка `f115`).</i></sub>
</p>

---

## Видео-шоурил

<details open>
<summary><b>Смотреть демо прямо на GitHub (раскройте или кликните по ссылкам выше)</b></summary>

**1 · `LMS Chrono` v2.1 — 4-Way: Chrono v3 vs old Chrono+LMS 1× vs HQ vs Default (15s)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_lms_chrono_4way.mp4

**2 · `Chrono Draft + (LMS Chrono)` HQ — Прыжок со скалы (15s)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_lms_chrono_hq_cliff.mp4

**3 · Temporal Desmear — Поперечный флаг (`L_raw`, 3-Way)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_temporal_desmear_flag.mp4

**4 · Mannequin Master v2.3 — Сетка 3×2 всех вариантов боя (Dragons Forever)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_mannequin_fight_grid.mp4

**5 · Temporal Desmear — 2D-анимация (Baseline vs X0 vs HyRo34 V3 vs ReTime vs De-RoPE)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_temporal_desmear_2d.mp4

**6 · Tessera HQ6 — 4-Way: Baseline vs Tile-Safe vs AutoTileRefs vs MicroGrain**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_tessera_4way_autotilerefs.mp4

**7 · Universal Garment Try-On v3.2 — SRC vs v3.1 vs v3.2 (3-Panel)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_wearact_v32_3panel.mp4

**8 · OpenJutsu 15s + FlatGrey + RelayVSR ×2 (Ferrari Swap, 2688×1152)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_openjutsu_car_hybrid.mp4

**9 · Ref2VA Scene Injection + Night Grade + VHS Glitch (3-Way)**
https://github.com/BenderBlender/H3-Agentic-Studio/raw/main/docs/assets/demo_ref2va_ambush_3way.mp4

</details>

---

## Интерфейсы

Один бэкенд — **три способа работы**: для быстрого старта, тонкой ручной режиссуры и автономных ИИ-агентов.

| Studio · Режим «Новичок» (`/`) | Studio · Режим «Профи» (`/`) |
|:---:|:---:|
| <img src="docs/assets/tela-studio-basic.png" width="100%" alt="Studio Basic Mode"> | <img src="docs/assets/tela-studio-pro.png" width="100%" alt="Studio Pro Mode"> |
| <sub>Пошаговая замена, карточки Skill #11/#12, A/B-шторка, автолимит GPU.</sub> | <sub>Мульти-референсы, `H3` 6-секционный промпт, `RefMod`, `ControlNet`, AI-помощник.</sub> |

### Flow · Нодовый редактор (`/flow`) — 15 паков · 41 нода · 41 шаблон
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

> **Чистая гигиена репозитория:** персональный конфиг (`studio_config.json`), веса (`*.safetensors`), бинарники (`bin/`, `bin_retime/`, `_build/`, `lib/`), референс-видео (`_Reference/`) и рабочие кэши (`work/`, `_tmp/`) исключены через `.gitignore`. Все временные файлы и сессии лаунчеры по умолчанию выносят на `V:\`.

---

## Структура и База знаний

| Раздел | Что внутри |
|---|---|
| [`studio/`](studio/) | FastAPI-сервер, UI «Новичок / Профи», `/api/swap/systems`, `/api/generate/wearact`, `/api/mannequin/*`, `/api/temporal-desmear/*`, `/api/lms/prompt-presets`, термоконтроль и **MCP-сервер** |
| [`tela_flow/`](tela_flow/) | Нодовый редактор (**15 паков · 41 нода · 41 шаблон**), включая `desmear.chrono_trigger`, `mannequin_master` и шаблоны `temporal_upscale_chrono_*`, компилятор, CLI и REST API |
| [`tools/`](tools/) | `mannequin_master.py`, `temporal_desmear_runner.py`, `temporal_desmear/`, `refmod_curve.py`, `h3_tessera_refine.py`, `h3_lms_restore.py`, `garment_tryon_hybrid.py`, `h3_sam3_crop_stitch.py`, `char_swap_runner.py`, `wearact_tryon.py`, `relay_video.py` |
| [`native/`](native/) | Исходный код C++20/CUDA движка (`INT4` / `W4A8` / `NVFP4`, Spark, `H3-VAE-MT`, `--refmod-curve`) |
| [`knowledge_base/`](knowledge_base/INDEX.md) | **12 проектных скиллов** с PDF-книгами, промптами, логами и сравнениями (`01` 3D-превиз → `07` Banodoco Hivemind → `08` Tessera & SAM3 → `09` Character & Garment Swap → `10` Ref2VA Injection & Glitch → `11` Mannequin Master → `12` Temporal Desmear) |
| [`docs/`](docs/) | [`TELA_FLOW_AGENT_GUIDE.md`](docs/TELA_FLOW_AGENT_GUIDE.md) · [`OPEN_H3_REGENERATE.md`](docs/OPEN_H3_REGENERATE.md) · [`BLOCKING_WORKFLOW_GUIDE.md`](docs/BLOCKING_WORKFLOW_GUIDE.md) · [`STUDIO_THERMAL.md`](docs/STUDIO_THERMAL.md) · [`prompt_guides/`](docs/prompt_guides/) |
| [`studio_tests/`](studio_tests/) | Модульные тесты воркфлоу, Mannequin Master, Temporal Desmear, Tessera, LMS Restore, SAM3, Flow и MCP |

---

## Лицензия и благодарности

Нативное ядро инференса основано на [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela). Условия лицензии — в [`LICENSE`](LICENSE). Порт `HyRo34 V3` использует веса `George0667` (**CC BY-NC 4.0 — только некоммерческое использование**); `Alex240z ReTime` — MIT.

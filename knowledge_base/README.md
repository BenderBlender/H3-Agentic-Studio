# База знаний проектов (`knowledge_base/`)

Здесь собраны переиспользуемые **скиллы-проекты** — накопленный опыт, рабочие пайплайны, роли для агентов (**Неона**, **Астры 6.3**, агентов **Tela Studio / Tela Flow**), готовые шаблоны, эталонный код и визуальные примеры.

> Для людей: откройте готовый печатный справочник **[`00_Knowledge_Base_Guide_RU.pdf`](00_Knowledge_Base_Guide_RU.pdf)** или PDF внутри интересующего скилла (например, [`01_previz_blocking_animation/README_RU.pdf`](01_previz_blocking_animation/README_RU.pdf)).

---

## Зачем эта папка

Когда вы начинаете похожую сцену, тестовый прогон или новый стиль анимации в **Tela 2.0 / Tela Flow**:
1. Вы даёте новому агенту ссылку на эту папку (`M:\Neyrosety\Tela_MiniMax-H3\knowledge_base`) или сразу на нужный скилл (`01_previz_blocking_animation`).
2. Агент за одно чтение понимает **контекст, структуру данных, правила дисков `M:`/`V:`, точные математические настройки и проверенные приёмы** — не изобретает конвейер с нуля.
3. После каждого удачного или неудачного эксперимента журнал внутри скилла пополняется, чтобы следующий агент учился на фактах.

---

## Карта директории

```text
knowledge_base/
├── 00_Knowledge_Base_Guide_RU.pdf     # Визуальный PDF-гид по всей базе (для людей)
├── README.md                          # Этот обзор
├── AGENTS.md                          # Авто-инструкция для любого агента при входе в папку
├── INDEX.md                           # Каталог всех скиллов с ролями, статусом и датами
├── HOW_TO_ADD_SKILL.md                # Стандарт: как создать новый скилл (для людей и агентов)
├── _build_pdfs.mjs                    # Генератор PDF из HTML через headless Chrome (V:-кэш)
├── _pdf_src/                          # HTML-исходники PDF-гайдов
├── _template_project_skill/           # Пустой шаблон нового скилла (для копирования)
├── 01_previz_blocking_animation/      # Скилл #01: 3D-превиз (v4fl_marked дефолт, 4 стиля, 2K)
├── 02_narrated_2d_cartoon/            # Скилл #02: Рисованный фильм по фонограмме
├── 03_blender_3d_artist/              # Скилл #03: Арт-дирекшн и 10×10 критика в Blender
├── 04_astra_environment_motion/       # Скилл #04: Браузерные 3D-миры (Afterlight) и Motion Astra 6.3
├── 05_blender_to_web/                 # Скилл #05: Сборка по числам (blender-by-parts) -> Three.js
├── 06_anymachine_rigs_and_shots/      # Скилл #06: Механические 0–1 риги (AnyMachine) и шоты (Spinner)
├── 07_banodoco_hivemind/              # Скилл #07: Быстрый read-only поиск по H3 в Banodoco Hivemind
├── 08_tessera_and_sam3_refinement/    # Скилл #08: Tessera B4p, Motion_Repair 0.5, tile_safe и SAM3
├── 09_character_and_garment_swap/     # Скилл #09: Замена персонажа (12 систем), Try-On v3.2 и WearAct-480p
├── 10_ref2va_scene_injection_and_glitch/ # Скилл #10: Внедрение героя в видео (Ref2VA), ночной грейд и глитч
├── 11_mannequin_master/                 # Скилл #11 (v2.3): Mannequin Master, 5+17k и матрица 005 motion-lock
└── 12_temporal_desmear/                 # Скилл #12 (v2.1): (Черновик)+(LMS Chrono) дефолт + Хроно+(LMS Chrono) HQ
```

---

## Быстрые команды для человека (скопируйте в чат)

### 1. Дать существующий скилл Неону или Астре для новой сцены
> «Работаем по базе знаний [`M:\Neyrosety\Tela_MiniMax-H3\knowledge_base`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base). Прочитай [`01_previz_blocking_animation/SKILL.md`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/01_previz_blocking_animation/SKILL.md) и роль Неона, затем поставь задачу Астре 6.3 по её роли. Сцена: [опишите сцену, референсы, длительность]. Не запускай GPU-рендер без моего подтверждения.»

### 2. Попросить любого агента создать новый скилл-проект (например, по стилю анимации)
> «Создай новый скилл в [`M:\Neyrosety\Tela_MiniMax-H3\knowledge_base`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base) строго по стандарту [`HOW_TO_ADD_SKILL.md`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/HOW_TO_ADD_SKILL.md) на базе шаблона [`_template_project_skill`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/_template_project_skill). Тема: [стиль анимации / конвейер / освещение]. Заполни роли, гайды, шаблоны, примеры на `M:` (тяжёлые видео оставь на `V:`), обнови `INDEX.md` и пересобери `README_RU.pdf` и `00_Knowledge_Base_Guide_RU.pdf`.»

---

## Список активных скиллов

Подробный реестр — в [`INDEX.md`](INDEX.md).

- **[`01_previz_blocking_animation`](01_previz_blocking_animation/SKILL.md)** (`active`, v2.0) — Производство 3D-превизов в Three.js (`marked` по умолчанию, `cubes_color` / `cubes` / `detailed`), стандарт **`v4fl_marked`** (`1/4` Ref-VAE `336×144` + FL2VA + Turbo v4, 6 шагов) + выбор `v4ref` / `base25` / `:prompt` + ControlNet **A–D** и `Open H3 Regenerate 2K`. [Витрина эксперимента](01_previz_blocking_animation/examples/experiment_showcase.html) · [Руководство PDF](01_previz_blocking_animation/README_RU.pdf).
- **[`02_narrated_2d_cartoon`](02_narrated_2d_cartoon/README.md)** (`active`, v1.0) — От записанного рассказа до рисованного фильма. [Интерактивная раскадровка](02_narrated_2d_cartoon/guides/PREVIS.md) · [Открыть сцену по фазам](02_narrated_2d_cartoon/examples/board.html) · [Руководство](02_narrated_2d_cartoon/README_RU.pdf) · [Задание для нового фильма](02_narrated_2d_cartoon/templates/brief.txt).
- **[`03_blender_3d_artist`](03_blender_3d_artist/SKILL.md)** (`active`, v1.0) — Арт-дирекшн и измеримая визуальная критика в Blender (`3d-artist-skill`): сверка по сетке 10×10, диагностика света, контактов и материалов.
- **[`04_astra_environment_motion`](04_astra_environment_motion/SKILL.md)** (`active`, v1.0) — Фотореалистичные браузерные 3D-окружения (OpenAI *Afterlight*: гибридный GI, WebGPU HDR, Web Audio) и код-управляемые motion-видео на Astra 6.3 (`@0xMovez`: `storyboard`, `first-cut`, `fine-tune`).
- **[`05_blender_to_web`](05_blender_to_web/SKILL.md)** (`active`, v1.0) — Командная сборка сложных моделей в Blender из файла чисел (`blender-by-parts`) + оптимизация, запекание и публикация в живой 60fps Three.js (`blender-to-web`).
- **[`06_anymachine_rigs_and_shots`](06_anymachine_rigs_and_shots/SKILL.md)** (`active`, v1.0) — Рабочие механические риги с `0..1` параметрами и автопроверкой коллизий (`AnyMachine`: из AI-меша, 6-сторонних листов или концепта) + сквозной шот с Houdini VDB и звуком (`Spinner`).
- **[`07_banodoco_hivemind`](07_banodoco_hivemind/SKILL.md)** (`active`, v1.0) — Быстрый read-only поиск советов, LoRA, воркфлоу и свежих обсуждений по MiniMax-H3 в базе Banodoco Hivemind (наполняемой `brain-of-bndc`). [`hivemind_h3.py`](07_banodoco_hivemind/reference_code/hivemind_h3.py) · [Примеры](07_banodoco_hivemind/examples/sample_h3_search.md) · [Руководство PDF](07_banodoco_hivemind/README_RU.pdf).
- **[`08_tessera_and_sam3_refinement`](08_tessera_and_sam3_refinement/SKILL.md)** (`active`, v1.0) — Эталон `Tessera B4p` (`σ=0.90→0`, Spark OFF), `Motion_Repair 0.5` *(с предупреждением про траекторию камеры)*, pre-flight сводка улучшайзеров, `tile_safe` против дубликатов (`001_robbie_dream`), пределы `X2 VAE` и `SAM3` плавающая маска. [Тех. гайд](08_tessera_and_sam3_refinement/guides/TECHNICAL_GUIDE.md) · [Журнал](08_tessera_and_sam3_refinement/guides/EXPERIMENTS_LOG.md) · [Руководство PDF](08_tessera_and_sam3_refinement/README_RU.pdf).
- **[`09_character_and_garment_swap`](09_character_and_garment_swap/SKILL.md)** (`active`, v1.0) — Единая матрица выбора систем замены персонажа и одежды (`Dead Heat 15s / 362f` и `s1`, `9/9 ready`): эталон **`OpenJutsu Grey Mannequin + base_25`**, 5 безмасковых LoRA (`Viggle FRO`, `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1`, `Preprocessor Map v1.0 FRO 0.99`), основной пресет одежды **`Universal Garment Try-On v3.2`** (`wearact_openjutsu_hybrid`, `0/305 low_sat`, `0` флагов `20f`, исправлен `0:02`) и быстрое превью **`WearAct-480p`** (`58.8 s`, `6.16 fps`). [Таблица](09_character_and_garment_swap/guides/SWAP_COMPARISON_MATRIX.md) · [Журнал](09_character_and_garment_swap/guides/EXPERIMENTS_LOG.md) · [Руководство PDF](09_character_and_garment_swap/README_RU.pdf).
- **[`10_ref2va_scene_injection_and_glitch`](10_ref2va_scene_injection_and_glitch/SKILL.md)** (`active`, v1.0) — Внедрение нового персонажа в готовое живое видео без маски (`Ref2VA INT8 base_25`, `--audio generate`), ночной цветокор + ISO-6400 и реалистичный V/H/S-глитч с сохранением криков (кейс `leaf_zombie_ambush`). [Тех. гайд](10_ref2va_scene_injection_and_glitch/guides/TECHNICAL_GUIDE.md) · [Журнал](10_ref2va_scene_injection_and_glitch/guides/EXPERIMENTS_LOG.md) · [Руководство PDF](10_ref2va_scene_injection_and_glitch/README_RU.pdf).
- **[`11_mannequin_master`](11_mannequin_master/SKILL.md)** (`active`, v2.3) — Перенос мизансцен и точного монтажа (`D1`, `A1+C1w/C4w`, `A1+C1/C4`), сетка `5+17k` и бенчмарк `005_fight_motion_lock_ab` (решение владельца `2026-12-25`: свободный режим как есть; в точном выбирать/комбинировать `1Б+LMS`, `1А`, `3-C1` для перерисовки реквизита; `3-C4` с оговоркой `S1/S6`; `ControlNet Depth` в резерве). [Матрица 4 вар.](11_mannequin_master/guides/FIGHT_MOTION_LOCK_MATRIX.md) · [Тех. гайд](11_mannequin_master/guides/TECHNICAL_GUIDE.md) · [Журнал](11_mannequin_master/guides/EXPERIMENTS_LOG.md) · [Витрина на V:](file:///V:/Tela_Output/Knowledge_Base_Demos/11_mannequin_master/Compare_Mannequin_Master.html) · [Драка 4 вар.](file:///V:/Tela_Output/Knowledge_Base_Demos/11_mannequin_master/Compare_Fight_Motion_Lock.html) · [Руководство PDF](11_mannequin_master/README_RU.pdf).
- **[`12_temporal_desmear`](12_temporal_desmear/SKILL.md)** (`active`, v2.1) — **По умолчанию для темпорального апскейла: `(Черновик) + (LMS Chrono)` (`lms_chrono`, 1 проход, `28.9 мин / 15 с`, коммерч.)**. **Запасной HQ: `Хроно Черновик + (LMS Chrono)` (`chrono_lms_chrono_hq`, 2 прохода, `56.5 мин / 15 с`, `#1` резкость и рампа).** Спокойные черновики остаются на быстром `LMS 1×` (`12.8 мин`). Альтернативы: сырой `Chrono Trigger v3`, `De-RoPE`, `HyRo34 V3` (`CC BY-NC 4.0`), `ReTime + vae_roundtrip`. Раннер `tools/temporal_desmear_runner.py`, Flow `15/41/41` (`desmear.chrono_trigger` + 3 шаблона), Studio `Video tab` + `Skill #12` (`/api/temporal-desmear/*`). [Журнал](12_temporal_desmear/guides/EXPERIMENTS_LOG.md) · [Витрина на V:](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [Руководство PDF](12_temporal_desmear/README_RU.pdf).

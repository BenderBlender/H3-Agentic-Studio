---
name: character-and-garment-swap
description: Единая матрица выбора и проверенные пайплайны замены персонажей, объектов и виртуальной примерки одежды в видео (MiniMax-H3 OpenJutsu Grey Mannequin + base_25, OpenJutsu FlatGrey + RelayVSR x2, Universal Garment Try-On v3.2 / wearact_openjutsu_hybrid Smooth GM + 2-Pass SubWindow, Viggle FRO, Akatz v1.5, Kobe v1, Alissonerdx v1.1, Preprocessor Map v1.0 FRO 0.99, chunked SAM3 RUN B и WearAct-480p).
version: "1.0"
updated: "2026-12-23"
agents: [neon, astra, studio]
status: active
---

# Скилл `09_character_and_garment_swap` — Замена персонажа и примерка одежды

Скилл объединяет результаты полного бенчмарка **12 конфигураций** на тяжёлом 15-секундном клипе с перестрелкой и 6 монтажными склейками (`Dead Heat`, 1988 VHS, `640×480`, `24 fps`, **`362/362` кадров**) на одной **RTX 4090 (24 GB)**, чтобы пользователь и агенты могли сразу выбрать оптимальный метод под задачу.

## Быстрое правило выбора (Decision Matrix)

| Задача | Рекомендуемая система | Почему |
|---|---|---|
| **Замена персонажа в многосклеечном видео (`>124f`), точные склейки, перекрытия, задний план и крупные планы** | **`OpenJutsu H3GreyMannequins` + `base_25`** (`CFG 1.0`, `grow=24 round`, `feather=14 outward`, `dd_soft=0.55`, `RAW`) | Единственная система с **12/12** совпадением склеек, без швов, куртки и ореола; при необходимости добавляется `ImageDetailContrast -0.2` под VHS |
| **Замена персонажа в коротком одиночном плане (`≤124f`, 1 герой), максимум скорости** | **`Viggle Remake FRO 0.98`** (`fl2va-int4`, 6 ш.) | `DiT 28.6s`, `50/50` resident в VRAM (`17.82 GiB`), без маски, точный 1:1 кадр на 4–5 с |
| **Короткий одиночный план (`≤124f`, 1 герой), мягкий кино-свет / максимальный реф** | **`Kobe202455 v1`** (`25` ш.) или **`Akatz v1.5`** (`8` ш.) | Самый естественный VHS-свет (`Kobe v1`) либо чёткая вспышка и поза (`Akatz v1.5`) |
| **Несколько похожих людей в коротком плане (`≤124f`)** | **`Alissonerdx Preprocessor Map v1.0 FRO 0.99`** (красный normal-гид, `--remake on`, `8` ш.) | Точно указывает **кого** менять (0 подмен не того актёра), не трогая остальных |
| **Замена автомобиля/крупного объекта на 15s (яркий хром/белая краска, дальние планы)** | **`OpenJutsu FlatGrey Silhouette` + `base_25` + `RelayVSR ×2 Композит`** (`--work-size 1344x576`, `10r+10o`, `dd_soft=0.55`, `detail_contrast=0.0`) | Шаблон `object_swap_openjutsu_hybrid_15s`: единый проход без шва (`f115→f116 = 24.40`), `RelayVSR ×2` в `2.61×` резче Lanczos при `98.3%` нативного фона; мелкие сегменты (`<160 px`) — доп. зум `flat_grey` + `--reverse-shot-auto` (`s2`: `×2.83`) |
| **Замена только одежды (эталон v3.2 — универсальный, без провалов на `0:02` и синей куртки)** | **`Universal Garment Try-On v3.2`** (`wearact_openjutsu_hybrid`, `tools/garment_tryon_hybrid.py`) | 6 стадий + 2-проходный подоконный Stage 5.5: чистый реф (`L_bg=101` + soft-knee), поплановый `SAM3` (`sim_t≥0.55`, `min_face_px=921`), криволинейная посадка воротника (`k=5` + L2-рампа), **бесшовный сглаженный серый манекен** (без `CLAHE`/`DoG`, нативный `--canvas`), `WearAct` якорь (`f186`), единый `Ref2VA base_25` + 2-проходный авто-ремонт (`unchanged_src_garment`, `wrong_garment_hue`, `20f` подо́кна, без склейки разных длинных шотов) и авто-VHS (`-0.22`). Все `362/362f`: **`0/305 low_sat`**, **`0` флагов `20f`**, `f063 mad 15.67→21.69`, `s4 shear 0.772`, `f168 MAD=2.16`, `s5` 0 лямки |
| **Замена только одежды (быстрое превью / фронтальные планы)** | **`WearAct-480p`** (`Wan2.2-5B` каузальный `4→2` ш. + выгрузка `T5`, `wearact_tryon`) | **`58.8s` стриминг (`6.16 fps`)** на `362f`! Идеальные склейки и кружево/вышивка на `f000–f297` *(⚠ без маски слабее на контровом плане со спины и безликом крупном плане)* |

> **Подробная сводная таблица с точными `[tela:perf]`, VRAM и ссылками на все видео:** [`guides/SWAP_COMPARISON_MATRIX.md`](guides/SWAP_COMPARISON_MATRIX.md).
> **Интерактивная сводная HTML-страница с видеоплеером (все архивные медиафайлы на `V:`):** [`Compare_All_Systems.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/09_character_and_garment_swap/Compare_All_Systems.html).
> **Инструкция по пресетам CLI (`9/9 ready`), Tela Flow (`13` паков / `35` нод / `33` шаблона, `char_swap` + `wearact.tryon` v3.2) и Studio (`/api/swap/systems`, `/api/generate/wearact`):** [`guides/PRESETS_AND_WORKFLOWS.md`](guides/PRESETS_AND_WORKFLOWS.md).

## Пошаговый пайплайн эталона (`OpenJutsu H3GreyMannequins` + `base_25`)

1. **Pre-flight сводка:** вывести пользователю чекпоинт, LoRA (`none`), `Motion_Repair=OFF`, `Spark=OFF`, `CodecOPSD=full`, `:max` референсы, `window_frames=0`, `denoise=1.0`, `cfg=1.0`, параметры маски.
2. **Маски (`SAM3` попланово):** отслеживать каждого актёра внутри его монтажных планов (`0..N-1` без протечек через склейки). Для экстремально крупного плана груди/рук (`s5`) объединять `black jacket` + `hand` + `ammo strap`, оставляя оружие и дым вне маски. Сгладить внутри планов (`k=3`).
3. **Обязательное превью рабочей маски:** всегда сохранять и отдавать пользователю ссылку на `*_mask_preview.mp4` (`grow=16..24`, `feather=14..18`, `32×32` сетка DiT-токенов).
4. **Серый манекен (`<Video 1>`):** внутри маски заменить актёра на размытый серый силуэт `grey = 0.45 + 0.45 * GaussianBlur(luma, 7.5)` — это **снимает старую одежду и лицо**, но передаёт позу, поворот головы и положение рук.
5. **Единый проход `tela.exe` (`--window-frames 0`, `362f` при `640×480`):**
   - `--canvas orig.mp4 --mask v4_soft.mp4:grow=24:feather=14:grow_shape=round:feather_mode=outward`
   - `--diff-diffusion on --diff-diffusion-softness 0.55 --denoise 1.0 --cfg 1.0 --spark off --ref-tokens full`
   - `--ref grey_mannequin_full362.mp4 --ref char_full.jpg:max --ref char_closeup.jpg:max`
   - Промпт: [`templates/openjutsu_grey_mannequin_prompt.txt`](templates/openjutsu_grey_mannequin_prompt.txt) (ссылается на «smooth grey figure in `<Video 1>`»).
6. **Финальная сборка (`RAW` без внешнего `stitch`):** взять **прямой выход `tela.exe`**, восстановить строго нетронутые кадры (без целевого героя, напр. `f157..185`, `f209..234`, `f298`) из исходника, подклеить AAC **без `-shortest`**. Для старой плёнки/VHS опционально применить `ImageDetailContrast` (`-0.2`, `sigma=6..8`).

## Пайплайн `WearAct-480p` и `Universal Garment Try-On v3.2` (примерка одежды)

- Веса: `V:\WearAct\weights\` (`Wan2.2-TI2V-5B` без DiT-шардов = `13.23 GiB` + `WearAct-480p/model.safetensors` = `9.31 GiB`, итого `22.54 GiB`).
- **Обязательная выгрузка `T5` на RTX 4090 24 GB:** стоковый `inference/main.py` держит `T5 (10.6) + DiT (9.3) + VAE (2.6) = 22.5 GiB` одновременно и уходит в OOM. Используйте [`reference_code/run_wearact_4090.py`](reference_code/run_wearact_4090.py) (кодирует `T5` → выгружает → запускает `DiT+VAE` в `16.22 GiB` peak alloc).
- **Эталон v3.2 (`tools/garment_tryon_hybrid.py`, пресет `wearact_openjutsu_hybrid`, 6 стадий + 2-проходный подоконный Stage 5.5):**
  1. **Очистка референса (`SAM3`):** студийный фон удаляется и заменяется на нейтральный серый `L_bg` (`[88..124]`) + soft-knee `[188..255]→[188..218]` при `video_p99_luma < 215` — исключает белые ореолы за плечами.
  2. **Поплановый `SAM3` (`mad_thresh=28.0, corr_thresh=0.55`):** каждый план отслеживается независимо с CIELab+HSV+spread матчингом целевого актёра (`sim_t ≥ 0.55`); чужие планы/перебивки полностью обнуляются (`0 px`, 100% нативный `SOURCE`), плюс щит на других актёров (`other_actor_shield`).
  3. **Разделённые анатомические маски + посадка воротника (`v3.1+`):** отдельно сохраняются `identity_head_hair`, `identity_face`, `preserve_fg_props` (удаляются оторванные пятна с плеч, `gun` не залезает в шею без руки, усилен `faceless close-up guard` `min_face_px=max(900, 0.3%)`, `face_ratio < 0.25`, заполнение `0`-px дропаутов с выравниванием по руке). В `_build_asymmetric_garment_masks`: временное сглаживание `k=5` (`[0.10,0.20,0.40,0.20,0.10]`), криволинейное эрозионное ядро (без ступенек) и истинная **евклидова рампа** (`distanceTransform`) воротниковой зоны — DiT сам достраивает 3D-воротник и жабо, а Stage 6 не вклеивает обратно старый чёрный воротник.
  4. **Бесшовный сглаженный серый манекен (`<Video 1>`, `v3.2`):** чистое масштаб-инвариантное гауссово размытие `sigma_base = (8.5 + 15.5 * t_cu) * sc` **без `CLAHE`/`DoG`** (не гравирует лацканы и швы старого пиджака в `<Video 1>`!). **`--canvas` (`canvas_pad.mp4`) обязательно остаётся нативным `work_src`** — закрашивание расширенной маски серым в `--canvas` создаёт тёмный ободок на стене под `--diff-diffusion` и держит планы серыми в Stage 5.
  5. **Якорь посадки (`WearAct-480p`) + Единый `Ref2VA INT8 base_25` проход (`≤362f`):** `f186` якорь на `L_bg`, `--window-frames 0`, `dd_soft=0.55`, `--mask-token-align on`, `Spark=OFF`, `--ref-tokens full`, `H3-VAE-MT FP16`, явные инструкции в промпте по высокому воротнику и жёсткой сцепке голова-плечи.
  6. **2-проходный подоконный Stage 5.5 (`v3.2`):** проверяет каждый активный план **и** скользящие окна `20f` (шаг `8f`) на `mannequin_mad < 14.0`, `sat < 0.32 * ref_sat`, `unchanged_src_garment` (`ab_to_src` vs `ab_to_ref`, `hue_ov_ref`) и `wrong_garment_hue` (`ab_to_ref ≥ 10.5`, `hue_ov_ref < 0.30`). Склеивает смежные планы **только** если хотя бы один короче `22f` (`combined ≤ 96f`), чтобы не объединять разные длинные планы через склейку. Проход 1 идёт на `--cfg 1.8`, повторная проверка Прохода 2 — на `--cfg 2.1` (с косинусным кроссфейдом для локальных окон `<45%` длинного плана).
  7. **Адаптивный композит под плёнку (Stage 6):** `lap_480` по центру `10%..82%` → авто `detail_contrast` (`-0.22`) + `grain_sigma=1.8`, потолок светов, оптический screen-blend дыма, `crf=12`, AAC **без `-shortest`**.
- **Обязательное превью маски одежды:** всегда сохраняйте и передавайте пользователю `*_mask_preview.mp4` (`mask_preview_garment_clothes_only.mp4`).
- Режимы `tryon_mode`: `hybrid` (по умолчанию), `openjutsu_full` (без WearAct), `wearact_only` (поплановый WearAct без перетекания склеек).
- Промпт: короткая инструкция для WearAct — [`templates/wearact_garment_tryon.txt`](templates/wearact_garment_tryon.txt); 6-секционный `Ref2VA` генерируется автоматически.

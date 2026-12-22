---
name: character-and-garment-swap
description: Единая матрица выбора и проверенные пайплайны замены персонажей и виртуальной примерки одежды в видео (MiniMax-H3 OpenJutsu Grey Mannequin + base_25, Viggle FRO, Akatz v1.5, Kobe v1, Alissonerdx v1.1, Preprocessor Map v1.0 FRO 0.99, chunked SAM3 RUN B и WearAct-480p).
version: "1.0"
updated: "2026-12-22"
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
| **Замена только одежды (сохранение лица, причёски, рук, оружия, склеек)** | **`WearAct-480p`** (`Wan2.2-5B` каузальный `4→2` ш. + выгрузка `T5`) | **`58.8s` стриминг (`6.16 fps`)** на `362f`! Идеальные склейки и кружево/вышивка на `f000–f249` *(⚠ без маски слабее на контровом плане со спины и безликом крупном плане)* |

> **Подробная сводная таблица с точными `[tela:perf]`, VRAM и ссылками на все видео:** [`guides/SWAP_COMPARISON_MATRIX.md`](guides/SWAP_COMPARISON_MATRIX.md).
> **Интерактивная сводная HTML-страница с видеоплеером (все 32 архивных файла на `V:`):** [`Compare_All_Systems.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/09_character_and_garment_swap/Compare_All_Systems.html).
> **Инструкция по пресетам CLI, Tela Flow (`char_swap` + 4 шаблона) и Studio (`/api/swap/systems`):** [`guides/PRESETS_AND_WORKFLOWS.md`](guides/PRESETS_AND_WORKFLOWS.md).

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

## Пайплайн `WearAct-480p` (кандидат в пресет «только одежда»)

- Веса: `V:\WearAct\weights\` (`Wan2.2-TI2V-5B` без DiT-шардов = `13.23 GiB` + `WearAct-480p/model.safetensors` = `9.31 GiB`, итого `22.54 GiB`).
- **Обязательная выгрузка `T5` на RTX 4090 24 GB:** стоковый `inference/main.py` держит `T5 (10.6) + DiT (9.3) + VAE (2.6) = 22.5 GiB` одновременно и уходит в OOM. Используйте [`reference_code/run_wearact_4090.py`](reference_code/run_wearact_4090.py) (кодирует `T5` → выгружает → запускает `DiT+VAE` в `16.22 GiB` peak alloc).
- Промпт: короткая инструкция с `[image1]` — [`templates/wearact_garment_tryon.txt`](templates/wearact_garment_tryon.txt).

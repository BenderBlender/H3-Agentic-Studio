# Пресеты, CLI, Tela Flow и Studio (`PRESETS_AND_WORKFLOWS.md`)

Все **9 систем** проверены на наличие моделей и готовы (`9/9 ready`). Основной пресет замены персонажа — **`openjutsu_grey_mannequin`**, запасной — **`viggle_remake_fro`**, основной пресет примерки одежды — **`wearact_openjutsu_hybrid`** (универсальный v3.2).

## 1. Проверка готовности одной командой

```powershell
$env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
C:\Python310\python.exe -B -X utf8 tools\char_swap_runner.py list
```

## 2. Единый CLI (`tools/char_swap_runner.py`, `tools/garment_tryon_hybrid.py`, `tools/wearact_tryon.py`)

### Основной: OpenJutsu Grey Mannequin + `base_25` (через `char_swap_runner.py` или `h3_sam3_crop_stitch.py`)
```powershell
M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe -B -u tools\char_swap_runner.py run `
  --system openjutsu_grey_mannequin --input input.mp4 --ref char_full.jpg --ref char_close.jpg `
  --masks shooter_masks_v4_soft.npz --prompt-file templates\openjutsu_grey_mannequin_prompt.txt `
  --detail-contrast -0.2 --full-frame --output out_oj_gm.mp4
```
Либо напрямую через расширенный **`tools/h3_sam3_crop_stitch.py`** (встроены фиксы `CTX=9f` на склейках и удаление `-shortest`):
```powershell
... h3_sam3_crop_stitch.py run --input input.mp4 --mode replace --replace-mode grey_mannequin `
  --full-frame --detail-contrast -0.2 --detail-contrast-sigma 6.0 `
  --lora-preset base_25 --denoise 1.0 --cfg 1.0 --masks masks.npz --ref char.jpg --prompt-file p.txt --output out.mp4
```

### Запасной: Viggle Remake FRO 0.98 (`6` ш., `FL2VA INT4`, `≤124f`)
```powershell
C:\Python310\python.exe -B -u tools\char_swap_runner.py run `
  --system viggle_remake_fro --input short_s1.mp4 --ref char_full.jpg `
  --prompt-file prompt_viggle.txt --output out_viggle.mp4
```

### Замена одежды v3.2 (рекомендуемый): `Universal Garment Try-On v3.2` (`tools/garment_tryon_hybrid.py`)
```powershell
$env:TEMP="V:\Tela_Cache\tmp"; $env:TMP="V:\Tela_Cache\tmp"; $env:TMPDIR="V:\Tela_Cache\tmp"
$env:TELA_VRAM_BUDGET="18gb"; $env:TELA_GPU_LIMIT="80"
M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe -B -u -X utf8 tools\garment_tryon_hybrid.py --mode hybrid `
  --input-video input.mp4 --reference-image costume.jpg `
  --output-video out_v32.mp4 --compare-video out_v32_3panel.mp4
```
Работает на **любом видео без заранее готовых масок**: Stage 1 очищает референс на нейтральный серый (`L_bg` + soft-knee), Stage 2 делает поплановый `SAM3` (`CIELab+HSV+spread`, `sim_t ≥ 0.55`) и обнуляет чужие перебивки, Stage 3 строит разделённые маски (`identity_head_hair`/`identity_face`/`preserve_fg_props`, `min_face_px=max(900, 0.3%)`, `0`-px выровненное заполнение дропаутов) + криволинейную евклидову рампу воротника (`k=5`), Stage 4 снимает `WearAct` якорь (`≤33f`) и строит **бесшовный сглаженный серый манекен** (`sigma_base=(8.5+15.5*t_cu)*sc`, без `CLAHE`/`DoG`, нативный `--canvas`), Stage 5 рендерит единый `Ref2VA INT8 base_25` проход (`≤362f`), **2-проходный подоконный Stage 5.5** проверяет шоты и окна `20f` на серый/исходный/неверно окрашенный остаток (`CFG 1.8 → 2.1` + негативный промпт, без склейки разных длинных шотов), Stage 6 подбирает `detail_contrast` по центру `10%..82%` + оптический дым + `crf=12` без `-shortest`. Режимы: `hybrid`, `openjutsu_full`, `wearact_only`.

### Быстрый проход одежды: `WearAct-480p` (`Wan2.2-5B`, `T5 offload`, `58.8s / 362f`)
```powershell
M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe -B -u tools\wearact_tryon.py `
  --input-video input.mp4 --reference-image costume.jpg --prompt-file templates\wearact_garment_tryon.txt `
  --output-video out_wearact.mp4 --compare-video out_wearact_3panel.mp4
```

### Остальные варианты (`--system`)
- `alisson_preprocessor_map` — автоматически строит красный normal-map гид (`Depth-Anything-V2-Large` → `BFSNodes::hybrid_tint`). Требует `--masks` или `--text`.
- `akatz_v15` — `Ref2VA + turbo8`, `er_sde`, 8 ш. (`≤124f`).
- `kobe_v1` — `Ref2VA`, 25 ш., мягкий VHS-свет (`≤124f`).
- `alisson_v11` — `Ref2VA + turbo8`, `--remake on`, 8 ш., `body_swap:` (`≤124f`).
- `base_25_soft` — `canvas+mask`, без манекена, `d=1.0`, `CFG 2.5 + --prompt-neg`.

## 3. Tela Flow (`13` паков / `35` нод / `33` готовых шаблона)

- **Пак `char_swap`** (`tela_flow/packs/char_swap/pack.py`):
  - **`char.swap`** — выбор любой из 7 систем замены персонажа (по умолчанию `openjutsu_grey_mannequin`, запасной `viggle_remake_fro`).
  - **`wearact.tryon`** — универсальная примерка одежды v3.2 (`tryon_mode={hybrid,openjutsu_full,wearact_only}`, `track_text`, `masks_npz`, `exclude_prompts`, `repair_mad_threshold`, `detail_contrast`; выход: `video`, `compare_video`, `mask_preview_mp4`, `mask_preview_jpg`).
- **Обновлён `h3.sam3_refine`** (`tela_flow/packs/sam3_refine/pack.py`):
  - Добавлены `replace_mode` (`standard`/`grey_mannequin`), `full_frame`, `detail_contrast`, `detail_contrast_sigma`, `cfg`, `prompt_neg` и 4 новых `char_swap` LoRA-пресета (`akatz_v15`, `kobe_v1`, `alisson_v11`, `alisson_prep_map`).
- **5 готовых шаблонов (категория «Замена персонажа и одежды», все `ready: true`):**
  1. **`char_swap_openjutsu_default`** *(рекомендуемый, основной для персонажа)*
  2. **`char_swap_viggle_fallback`** *(рекомендуемый, запасной `≤124f`)*
  3. **`char_swap_preprocessor_map_multi`** *(2+ похожих людей, `≤124f`)*
  4. **`object_swap_openjutsu_hybrid_15s`** *(замена автомобиля/крупного объекта 15s, `flat_grey + RelayVSR ×2`)*
  5. **`wearact_garment_tryon`** *(рекомендуемый, одежда: по умолч. `tryon_mode=hybrid` Universal Garment Try-On v3.2, `track_text="person"`; быстрый `wearact_only` `58.8 s`)*

## 4. Tela Studio (`studio/app.py`, `studio/static/index.html`)

- Во вкладке **«Замена персонажа»** (и в «Новичок», и в «Профи»!) верхний блок **«Suite · Пресеты замены персонажа и одежды»** показывает все **9/9** систем (`●` живой статус готовности), включая **`wearact_openjutsu_hybrid`** (рекомендуемый для одежды) и **`wearact_tryon`** (быстрый 59s), подсказку `best_for`, поле `track_text / .npz`, кнопку запуска, ссылку `/flow` и кнопку **«Таблица тестов (HTML)»**.
- Новые REST-эндпоинты:
  - `GET /api/swap/systems` — список и диагностика `9/9` систем + ID шаблонов Flow.
  - `GET /api/swap/kb-matrix` — отдаёт интерактивную HTML-таблицу с `V:\Tela_Output\Knowledge_Base_Demos\09_character_and_garment_swap\Compare_All_Systems.html`.
  - `POST /api/generate/char-swap` — запуск любой из 7 систем замены персонажа.
  - `POST /api/generate/wearact` — запуск примерки одежды **v3.2** (`tryon_mode=hybrid|openjutsu_full|wearact_only`, по умолч. `track_text="person"` без тихого отката на `wearact_only`, `masks_npz`/`track_text`, `exclude_prompts`, `repair_mad_threshold`, `detail_contrast`).

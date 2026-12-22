# Пресеты, CLI, Tela Flow и Studio (`PRESETS_AND_WORKFLOWS.md`)

Все **8 систем** проверены на наличие моделей и готовы (`8/8 ready`). Основной пресет по умолчанию — **`openjutsu_grey_mannequin`**, запасной — **`viggle_remake_fro`**.

## 1. Проверка готовности одной командой

```powershell
$env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
C:\Python310\python.exe -B -X utf8 tools\char_swap_runner.py list
```

## 2. Единый CLI (`tools/char_swap_runner.py` и `tools/wearact_tryon.py`)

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

### Замена одежды: `WearAct-480p` (`Wan2.2-5B`, `T5 offload`, `58.8s / 362f`)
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

## 3. Tela Flow (`13` паков / `34` ноды / `31` готовый шаблон)

- **Новый пак `char_swap`** (`tela_flow/packs/char_swap/pack.py`):
  - **`char.swap`** — выбор любой из 7 систем замены персонажа (по умолчанию `openjutsu_grey_mannequin`, запасной `viggle_remake_fro`).
  - **`wearact.tryon`** — виртуальная примерка одежды (`video` + `garment` + `prompt` → `video` + `compare_video`).
- **Обновлён `h3.sam3_refine`** (`tela_flow/packs/sam3_refine/pack.py`):
  - Добавлены `replace_mode` (`standard`/`grey_mannequin`), `full_frame`, `detail_contrast`, `detail_contrast_sigma`, `cfg`, `prompt_neg` и 4 новых `char_swap` LoRA-пресета (`akatz_v15`, `kobe_v1`, `alisson_v11`, `alisson_prep_map`).
- **4 готовых шаблона (категория «Замена персонажа и одежды», все `ready: true`):**
  1. **`char_swap_openjutsu_default`** *(рекомендуемый, основной)*
  2. **`char_swap_viggle_fallback`** *(рекомендуемый, запасной `≤124f`)*
  3. **`char_swap_preprocessor_map_multi`** *(2+ похожих людей, `≤124f`)*
  4. **`wearact_garment_tryon`** *(рекомендуемый, одежда)*

## 4. Tela Studio (`studio/app.py`, `studio/static/index.html`)

- Во вкладке **«Замена персонажа»** добавлен верхний блок **«Suite · Пресеты замены персонажа и одежды»** со списком всех 8 систем (`●` живой статус готовности), подсказкой `best_for`, полем `track_text / .npz`, кнопкой запуска, ссылкой на **Tela Flow** и кнопкой **«Таблица тестов (HTML)»**.
- Новые REST-эндпоинты:
  - `GET /api/swap/systems` — список и диагностика `8/8` систем + ID шаблонов Flow.
  - `GET /api/swap/kb-matrix` — отдаёт интерактивную HTML-таблицу с `V:\Tela_Output\Knowledge_Base_Demos\09_character_and_garment_swap\Compare_All_Systems.html`.
  - `POST /api/generate/char-swap` — запуск любой из 7 систем замены персонажа.
  - `POST /api/generate/wearact` — запуск примерки одежды `WearAct-480p`.

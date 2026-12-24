# Руководство для агентов: 3D-превиз в Tela (`v4fl_marked` по умолчанию + выбираемые альтернативы и ControlNet A–D)

Эта инструкция описывает производственный стандарт **Tela Flow** и **Tela 0.5.20 (`tela.exe`)** для превращения Three.js / Blender / Maya / UE 3D-превизов в фотореалистичное кино-видео (`1344×576` и далее `2688×1152`) с точным удержанием ролей, траектории камеры и прыжков **без переноса примитивных коробок и серой угловатой геометрии**.

> Полный скилл-пайплайн с ролями Неона и Астры 6.3, 4 стилями превиза (`marked`, `cubes_color`, `cubes`, `detailed`), шаблонами промптов, витриной эксперимента [`examples/experiment_showcase.html`](../knowledge_base/01_previz_blocking_animation/examples/experiment_showcase.html) и журналом экспериментов находится в Базе знаний: **[`../knowledge_base/01_previz_blocking_animation/SKILL.md`](../knowledge_base/01_previz_blocking_animation/SKILL.md)** (каталог: [`../knowledge_base/INDEX.md`](../knowledge_base/INDEX.md)).

---

## 1. Стандарт по умолчанию (`v4fl_marked`) vs классический `:prompt` + ControlNet

### Новый стандарт по умолчанию для 3D-превиза — **`v4fl_marked`** (шаблон `tela_previz_v4fl_marked`)
По итогам 15-секундного бенчмарка `002_riviera_chase_15s` (`896×384` → `1344×576` → `2688×1152`) владельцем выбран стандарт по умолчанию **`v4fl_marked`**:
1. **Вход превиза — прямой `1/4` Ref-VAE без `:prompt` и без ControlNet:** исходный превиз `marked` (`896×384`) сжимается ровно до `1/4` стороны целевого рендера — **`336×144` (`:0.046142578125mp`) для `1344×576`** (без звука `-an`). Кнопка `T (:prompt)` на `input.videos` **ВЫКЛЮЧЕНА**, в ноде `tela.video` включено `ref_video_scale = "quarter_guide"`.
   - *Почему именно `1/4` Ref-VAE:* полноразмерный 1:1 Ref-VAE переносит низкополигональные скалы/мех и замедляет DiT вдвое (`guide_ms=12254.7`), а чистое `:prompt` (+ ControlNet A–D) на длинных 15с пролётах с облётом `192°` нередко разворачивает движение зеркально (`→` вместо `←`). На `1/4` разрешении траектория `←` и оба прыжка фиксируются **на 100%**, кодирование длится `~720 мс`, а в **`1344×576`** синтетические буквы (`P1/P2/P3/CAR/RAMP`) и оранжевый цвет полностью растворяются!
2. **Модель и LoRA:** `minimax_h3_fl2va_pruned_int8_convrot.safetensors` + `minimax_h3_turbo_v4_step600_ema_fl2va_tela` (`_overlay:1:fold` + `_tela:1:branch`, автоматически расширяется Tela Flow при `lora_mode="branch"`).
3. **Сэмплинг и рефы:** `1344×576`, `seconds=15.0` (`360f` → `362` внутри `tela.exe`), `6` шагов `euler`, `cfg=1`, `shift=12/3`, `spark="off"`, фото-референсы `<Picture 1..4>` по `:0.25mp` (`ref_image_size="previz_0_25mp"`), `ref_tokens="full"` (`CodecOPSD` выкл.), `ref_vlm_drop="off"`, `vram_budget="17gb"`.

> **Важно:** общий стандарт Open H3 `#10` (`turbo_8step_dynamic_cfg`) для обычной текстовой/фото генерации без 3D-превиза, `CodecOPSD OFF` и политика `Spark OFF` на черновиках остаются **без изменений**.

---

## 2. Все выбираемые варианты для пользователя (категория `ControlNet и контроль`)

Агенты должны сохранять выбор превиза, промпта, LoRA/базы и способа кондиционирования — все 7 шаблонов доступны в меню Tela Flow:

| Шаблон (`template_id`) | Канал превиза | Чекпоинт / LoRA | Шагов | Когда выбирать |
|---|---|---|---:|---|
| **`tela_previz_v4fl_marked`** ★ **(Default)** | Прямой **`1/4` Ref-VAE** (`336×144`, `:prompt` ВЫКЛ) | `FL2VA INT8` + `Turbo v4` (`fold+branch`) | 6 | **Рабочий стандарт:** лучший баланс скорости (~9.7 мин за 15с) и удержания ролей/траектории в `1344×576`. |
| `tela_previz_v4ref_direct` | Прямой `1/4` Ref-VAE | `Ref2VA INT8` + `Turbo v4` (`fold+branch`) | 6 | Альтернатива `Ref2VA` (на `cubes_color` хуже `v4fl`: удержала синий штырь за Бендером). |
| `tela_previz_base25_direct` | Прямой `1/4` Ref-VAE | `Ref2VA INT8`, LoRA `none` | 25 | **Эталон чистоты в паре с `cubes_color`** (ноль полос кратера и знаков), но в ~3× медленнее (`26–33 мин`). |
| `tela_blocking_controlnet_prompt` (**B**) | **`:prompt`** (`T` ВКЛ) + Жёсткий Depth | `Ref2VA INT8` + `Turbo 8step` (`branch`) | 8 | Дефолт внутри линейки ControlNet **A–D** (`strength=0.75`, `0.0–0.45`, 4/8 шагов) — полное сокрытие RGB от VAE. |
| `tela_blocking_preset_a` (**A**) | Только **`:prompt`** (`T` ВКЛ) | `Ref2VA INT8` + `Turbo 8step` | 8 | Максимум творческой свободы (0/8 шагов ControlNet), риск зеркального разворота. |
| `tela_blocking_preset_c` (**C**) | **`:prompt`** (`T` ВКЛ) + Мягкий Depth (`gblur`) | `Ref2VA INT8` + `Turbo 8step` | 8 | Верх зоны **B–C** (`strength=0.80`, `0.0–0.45`, 4/8 шагов) для удержания объёмов. |
| `tela_blocking_preset_d` (**D**) | **`:prompt`** (`T` ВКЛ) + Ультра-ранний Depth | `Ref2VA INT8` + `Turbo 8step` | 8 | **Критичная нижняя граница** (`strength=0.60`, `0.0–0.22`, 2/8 шагов) — ниже теряются мелкие жесты. |

### Четыре поддерживаемых стиля 3D-превиза (выбираются независимо)
1. **`marked`** *(по умолчанию)* — 6 цветных кубов + белые ID (`P1 #22C55E`, `P2 #EF4444`, `P3 #2563EB` + рука `#3B82F6`, `CAR #C026D3`, `RAMP #F97316 >>>`, `GAP #FACC15/#111111` на сером фоне). В `1344×576` буквы и оранжевый цвет исчезают.
2. **`cubes_color`** — только 4 однотонных блока актёров (`P1/P2/P3/CAR` + палочка взмаха) **без букв, стрелок `>>>` и полос `GAP`** (рампа и кратер серые). Убирает полосы на кратере.
3. **`cubes` / `cubes_gray`** — нейтрально-серые габаритные кубы; в `1344×576` `v4fl` растворяются, в `896` и `base25` могут оставлять серый ящик в авто.
4. **`detailed`** (`?form=1`) — скруглённые серые манекены без квадратной крыши-навеса.

---

## 3. Математика `1/4` Ref-VAE и расчёт шагов ControlNet (`--shift 12/3`)

### Direct `1/4` Ref-VAE
```text
gw = max(16, (W // 4) // 16 * 16)
gh = max(16, (H // 4) // 16 * 16)
mp = (gw * gh) / 1_048_576
```
- Для `1344×576`: `336×144` → **`0.046142578125mp`** (`guide_ms ≈ 713–806 мс`).
- Для `896×384`: `224×96` → **`0.0205078125mp`** (`guide_ms ≈ 277–280 мс`).

### Альтернатива ControlNet A–D (`--steps 8 --shift 12/3`)
Сетка сигм Turbo 8-step: `[1.0000, 0.9882, 0.9730, 0.9524, 0.9231, 0.8780, 0.8000, 0.6316]` (порог `lo = shift_sigma(1 - end, 1, 12.0)`):
- Пресет **A** (без `controlnet.union`): `0 / 8 шагов`.
- Пресет **D** (`end=0.22`, `lo=0.9770`): `2 / 8 шагов` (критический минимум).
- Пресеты **B, C** (`end=0.45`, `lo=0.9362`): `4 / 8 шагов` (оптимум в ветке ControlNet).
- **Мягкая глубина для C:** `ffmpeg -y -i depth.mp4 -vf "gblur=sigma=10:steps=2" -c:v libx264 -crf 14 -pix_fmt yuv420p depth_soft.mp4` (`sigma=12..14` для `1344×576`).
- **Depth-конвенция:** ближе = светло (`#FFFFFF`), дальше = темно, небо = `#000000`, линейная `clamp((far - zView) / (far - near), 0, 1)`, без тумана/частиц; округлый макет (`?form=1`) без плоской крыши-навеса.

---

## 4. Жёсткие правила движка, портретных рефов и 2K Regenerate

1. **Сетка кадров `5 + 17*k` (`seconds <= 15.0` в `tela.video`):** `native/src/engine/geometry.cpp` работает строго на `5, 22, 39, 56, 73, 90, 107, 124, ..., 345, 362` кадрах (`24 fps`). При запросе `--frames N` выход округляется **вверх** (`round_up_frames`: `360 → 362`, `17 → 22`, `46 → 56`), а любой `--ref` видеогайд короче `F_pad` **молча обрезается вниз** через `clip_frames()` (`360 → 345` теряет 15 кадров, `17 → 5` теряет 12 из 17 кадров!). Перед запуском дополняйте видеогайд последним кадром (`tpad=stop_mode=clone:stop={F_pad - N}`), нарезанный WAV — тишиной (`apad`), передавайте `--frames {F_pad}`, а после рендера обрезайте ровно до `-frames:v N` и муксируйте звук **без `-shortest`**.
2. **При ControlNet:** `step_cache="off"`, `ref_cache="off"`, `--window-frames 0`, `video_vae="native"`, `spark="off"`, `ref_tokens="full"`, `vram_budget="17gb"` для 15с на свободной 24 GB GPU.
3. **Не подавайте `:prompt` видео в `h3.draft`:** используйте `tela.video`.
4. **Гигиена референсов `<Picture 1..N>`:**
   - Избегайте 3-видовых turnaround-листов на `<Picture 1>` (провоцируют коллаж на `f0`) и всегда ставьте в промпт строку `Frame 1 is a full-bleed continuous live-action cinema frame...`.
   - **Лица персонажей:** не подавайте узкие (`1:2.78`) стилизованные плакаты с посторонним текстом (как `ref_02_sofia_portrait.png` `736×2048` с `SEI / E KIT` и клипсами вместо заявленных колец и перчаток) — на `:0.25mp` он сжимается до `~320×864`, а в общих планах `1344×576` голова пилота всего ~`30–35 px` (~2 ячейки латента Video VAE). Берите чистый квадратный/крупный фотопортрет без надписей.
5. **Stage 2 `Open H3 Regenerate 2K` (`2688×1152`, `360f`, Spark ON):**
   - Экспортируйте нативный `draft.safetensors` через `bin\h3_thermal.dll` (`v0.5.18`, при запросе `frames=362` срежьте `draft.mp4` до `[:360]`, снимите `TELA_VRAM_BUDGET`, стейджите `--output` в `V:\Tela_Cache\tmp\`, `torch` импортируйте лениво). Паритет `v0.5.18` vs CLI `v0.5.20`: `MEAN_MAE_RGB = 35.1328` (та же хореография).
   - Используйте **очищенный 6-секционный промпт** без `<Video 1>` и цветных кубов + 2D-рефы `:1.5mp`.
   - **Classic 5 шагов (`--refine-steps 5 --start-sigma 0.48`)** — лучший баланс скорости (`wall=1846.96s` = `2.35×` быстрее `IC hf8`) и швов (`seam_l1=0.0294` vs `0.0670`); внешний `1/4` видео-гайд на `σ=0.48` избыточен (`MAE=3.1331`). **`IC hf8` (`σ=1.0`, 8 шагов)** выбирайте для зачистки цветных ореолов и смягчения света (`wall=4348.04s`). Дефекты черновика (полосы кратера, маячок) нужно исправлять на Stage 1 до 2K.

---

## 5. Промпты и результаты 15с бенчмарка (`002_riviera_chase_15s`)

Все 5 готовых шаблонов промптов лежат в [`../knowledge_base/01_previz_blocking_animation/templates/`](../knowledge_base/01_previz_blocking_animation/templates/) (`prompt_marked_template.txt`, `prompt_cubes_color_template.txt`, `prompt_cubes_template.txt`, `prompt_detailed_template.txt`, `prompt_regen2k_clean_template.txt`). Всегда соблюдайте 6-секционную схему `Ref2VA` (`subject_definitions:`, `summary: [reference generation]`, `retention_analysis:` с `weak_reference` для `<Video 1>`, `detailed_description: [Shot 1]` с полным кадром `f0`, экранным направлением и секундами, `overall_soundscape:`, `non_diegetic_music:`).

### Ключевые замеры (`1344×576`, `362f` Direct Ref-VAE `336×144` и `2688×1152` 2K)

| Этап / Дубль | Конфигурация | `wall_s` | `total` | `МБ` | Вердикт |
|---|---|---:|---:|---:|---|
| **`v4fl_marked` ★ (Default)** | `FL2VA` + `Turbo v4` (6 ш.), `marked` | `584.43s` | `503.62s` | `26.51` | **По умолчанию:** 100% ←, буквы и оранжевая рампа растворились, чистый салон авто |
| `v4fl_cubes_color` | `FL2VA` + `Turbo v4` (6 ш.), `cubes_color` | `682.59s` | `461.67s` | `23.87` | Чистейший Turbo v4: ноль цветных кубов и ноль синего штыря |
| `v4fl_detailed` / `v4fl_cubes_gray` | `FL2VA` + `Turbo v4` (6 ш.) | `557.97s` / `536.81s` | `445.80s` / `460.99s` | `25.76` / `23.07` | Без гранёных скал и серого ящика в салоне |
| `v4ref_cubes_color` | `Ref2VA` + `Turbo v4` (6 ш.), `cubes_color` | `590.90s` | `515.90s` | `18.22` | Оставил синий штырь за Бендером (`f90–f245`) |
| `base25_cubes_color` 🏆 | `Ref2VA`, LoRA `none` (25 ш.), `cubes_color` | `1733.31s` | `1589.76s` | `15.23` | Чистейший эталон из 9 прогонов (ноль полос и знаков, но ×3 медленнее) |
| **2K `std_s048_2d`** ★ | Classic 5 ш., `σ=0.48`, 2D-рефы | `1846.96s` | `1653.08s` | `91.90` | Оптимум 2K (`seam_l1=0.0294`, `2.35×` быстрее `IC hf8`) |
| 2K `ic_hf8_2d` | `IC hf8` 8 ш., `σ=1.0`, 2D-рефы | `4348.04s` | `4159.05s` | `89.83` | Лучше всех вычистил голубой ореол у пальцев (`f45`, `seam_l1=0.0670`) |

Полный архив (включая все 12 дублей матрицы `896×384` ControlNet A–D + `RelayVSR ×2`): [`examples/experiment_showcase.html`](../knowledge_base/01_previz_blocking_animation/examples/experiment_showcase.html) · [`Compare_1344_V4_vs_Base.html`](file:///V:/Tela_Output/Sessions/2026-12-15/002_riviera_chase_15s/Compare_1344_V4_vs_Base.html) · [`Compare_Regen2K_v4fl_marked.html`](file:///V:/Tela_Output/Sessions/2026-12-15/002_riviera_chase_15s/Compare_Regen2K_v4fl_marked.html) · [`Compare_Previz_vs_Takes.html`](file:///V:/Tela_Output/Sessions/2026-12-15/002_riviera_chase_15s/Compare_Previz_vs_Takes.html).

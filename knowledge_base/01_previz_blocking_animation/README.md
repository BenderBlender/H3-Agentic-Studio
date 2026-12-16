# Скилл #01 · 3D-превиз, `v4fl_marked` (`1/4` Ref-VAE) и 2K Regenerate (v2.0)

> Красивый печатный справочник: **[`README_RU.pdf`](README_RU.pdf)**  
> Интерактивная HTML-витрина эксперимента (сравнение всех роликов и промптов): **[`examples/experiment_showcase.html`](examples/experiment_showcase.html)**  
> Автономный демо-пакет с MP4 на `V:`: **[`V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\Compare_Experiment_Showcase.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/01_previz_blocking_animation/Compare_Experiment_Showcase.html)**

Этот скилл учит **Неона**, **Астру 6.3** и агентов **Tela Studio / Tela Flow** превращать идею сцены в 5–15-секундную динамичную анимацию с облётом камеры, прыжками и точным удержанием ролей без переноса «коробок» и низкополигональной геометрии.

## Базовый стандарт (`v4fl_marked`) и свободный выбор вариантов

По умолчанию для агентов установлена связка **`v4fl_marked`**:
- Three.js превиз **`marked`** (6 семантических цветов + коды `P1/P2/P3/CAR/RAMP/GAP`) уменьшается до **`1/4` стороны** (`336×144` `:0.046142578125mp` для финала `1344×576`) и подаётся **напрямую в Ref-VAE без `:prompt` и без ControlNet** в **`minimax_h3_fl2va_pruned_int8_convrot`** + **`Turbo v4` (`step600_ema`)** (6 шагов, фото-рефы `:0.25mp`).
- Траектория `←` и все тайминги удерживаются на 100%, а синтетические буквы и коробчатые грани в `1344×576` растворяются.
- **Все альтернативы остаются доступными для выбора:**
  1. **4 стиля превиза:** `marked` *(дефолт)* · `cubes_color` *(чистые цветные кубы без букв/стрелок/полос)* · `cubes` / `cubes_gray` *(серые кубы)* · `detailed` *(скруглённые манекены `?form=1`)*.
  2. **Модель / LoRA:** `v4fl` (`FL2VA` + Turbo v4, 6 шагов — *дефолт*) · `v4ref` (`Ref2VA` + Turbo v4, 6 шагов) · `base25` (25 шагов без LoRA — чистейший эталон в паре с `cubes_color`, ~3× медленнее) · `turbo_8step`.
  3. **Способ передачи превиза:** прямой **`1/4` Ref-VAE** *(дефолт)* или классический **`:prompt` + ControlNet Depth A–D** (по умолчанию внутри ветки ControlNet — Пресет **B**).
  4. **Финал 2K (`2688×1152`):** `Open H3 Regenerate 2K` (`Classic 5 шагов, σ=0.48` как лучший баланс скорость/стыки/деталь или `IC hf8 σ=1.0` для зачистки ореолов) либо `RelayVSR ×2`.

---

## Готовые промпты для владельца

### Поставить новую сцену по стандарту `v4fl_marked` (с возможностью выбора)
> «Используй скилл [`01_previz_blocking_animation/SKILL.md`](SKILL.md) (v2.0) и роли Неона/Астры. Подготовь превиз по умолчанию `marked` (и при необходимости альтернативу `cubes_color` / `cubes` / `detailed`), подготовь `1/4` гайд, промпты и провалидируй граф `tela_previz_v4fl_marked`. Сюжет: [опишите сцену, референсы, секунды]. GPU пока не запускай — напиши, когда всё будет готово.»

### Обновить базу после новых тестов
> «Дополни [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) и `examples/experiment_showcase.html` результатами новой сессии `V:\Tela_Output\Sessions\...`, при необходимости обнови рекомендации в [`SKILL.md`](SKILL.md) и пересобери PDF через `node knowledge_base/_build_pdfs.mjs catalog 01_previz_blocking_animation`.»

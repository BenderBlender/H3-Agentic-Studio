# Архив тестовых видео и превью (`examples/`)

В соответствии с контрактом дисков (`M:` — только текст, PDF и лёгкие `.jpg`), все **43 архивных файла (побайтное копирование без жёстких ссылок)** находятся на **`V:`**:

- **Интерактивная сводная HTML-страница (с встроенным `<video>`-плеером):**
  [`Compare_All_Systems.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/09_character_and_garment_swap/Compare_All_Systems.html)
- **Папка архива:** `V:\Tela_Output\Knowledge_Base_Demos\09_character_and_garment_swap\`
  - `videos_15s/` — **18** полных 15-секундных роликов (`362/362f`, AAC без `-shortest`, включая `wearact_oj_hybrid_15s.mp4`, `wearact_oj_hybrid_compare_3panel.mp4`, `wearact_oj_v30_vs_v31_collar_3panel.mp4` и `wearact_oj_v31_vs_v32_fix_3panel.mp4`)
  - `videos_s1/` — **5** роликов одиночного плана `s1_crouch` (`124f`)
  - `guides/` — **5** файлов: рабочие маски (`mask_preview_garment_clothes_only.mp4`, `mask_preview_v4_soft.mp4`, `mask_preview_v3_helmet.mp4`) и видео-гиды (`guide_openjutsu_grey_mannequin.mp4`, `guide_alisson_normal_map.mp4`)
  - `sheets/` — **11** сводных матриц и листов сравнения (`01..10` + `04b`, включая `10_wearact_v32_02s_fix.jpg`)
  - `refs/` — **3** исходных референса персонажа и исторического костюма Met Museum CC0

## Лёгкие превью на `M:` (17 файлов, `<1 МБ` каждый)

| Файл | Описание |
|---|---|
| `01_full15s_all_systems_matrix.jpg` | Единая матрица `13 систем × 10 кадров` (`362/362` на всех дорожках `15s`) |
| `02_s1_single_shot_7systems.jpg` | Сравнение 7 систем на коротком одиночном плане `s1_crouch` (`124f`) |
| `03_wearact_emerald_suit_hires.jpg` | Крупное парное сравнение `ORIG` vs `WearAct-480p` (`f000..f352`) |
| `03b_wearact_costume_ref.jpg` | Референс костюма (The Met Museum CC0, 1740–1760 гг.) |
| `04_preprocessor_map_guide.jpg` | Красный normal-map гид (`Depth-Anything-V2-Large` → `hybrid_tint`) |
| `04b_preprocessor_map_result.jpg` | `ORIG` vs `GUIDE` vs `OJ_GM` vs `Preprocessor Map v1.0 FRO 0.99` |
| `05_base25_denoise_cfg_diag.jpg` | Диагностика `denoise`/`cfg` на `base_25` (`s1_crouch`) |
| `06_openjutsu_grey_mannequin_guide.jpg` | Серый манекен-гид OpenJutsu (`H3GreyMannequins`) |
| `wearact_v2_clothes_mask.jpg` | Маска одежды clothes-only (пример v2/v3) |
| `wearact_v2_hybrid_s4_s5.jpg` | Ранний гибридный тест v2 на планах `s4`/`s5` |
| `wearact_v2_hybrid_s5_all_fixed.jpg` | Тест v2 на `s5` после фикса лямки и оружия |
| `wearact_v3_clean_ref.jpg` | Очистка референса на нейтральный серый `L_bg` + soft-knee |
| `wearact_v3_s2_strip.jpg` | Раскадровка `s2` (`f186..f207`) после Stage 5.5 |
| `wearact_v3_overview.jpg` | Полный обзор кадров Universal Garment Try-On |
| `wearact_v3_fix_comparison.jpg` | Сравнение ключевых исправлений v3 vs v3.2 (`f140`, `f168`, `s3/s4`, `s5`) |
| `wearact_v31_collar_cohesion.jpg` | Проверка криволинейной посадки воротника и сцепки шеи (`s3`/`s4`, v3.1) |
| `wearact_v32_02s_fix.jpg` | Исправление пропадания костюма на `0:02` (`f036..f105`, `f063`: v3.1 vs v3.2) |

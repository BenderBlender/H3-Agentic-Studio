# Архив тестовых видео и превью (`examples/`)

В соответствии с контрактом дисков (`M:` — только текст, PDF и лёгкие `.jpg`), все **32 архивных файла (`109.54 МБ`, побайтное копирование без жёстких ссылок)** находятся на **`V:`**:

- **Интерактивная сводная HTML-страница (с встроенным `<video>`-плеером):**
  [`Compare_All_Systems.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/09_character_and_garment_swap/Compare_All_Systems.html)
- **Папка архива:** `V:\Tela_Output\Knowledge_Base_Demos\09_character_and_garment_swap\`
  - `videos_15s/` — все 14 полных 15-секундных роликов (`362/362f`, AAC без `-shortest`)
  - `videos_s1/` — 5 роликов одиночного плана `s1_crouch` (`124f`)
  - `guides/` — рабочие маски (`mask_preview_v4_soft.mp4`, `mask_preview_v3_helmet.mp4`) и видео-гиды (`guide_openjutsu_grey_mannequin.mp4`, `guide_alisson_normal_map.mp4`)
  - `sheets/` — сводные матрицы кадров
  - `refs/` — исходные референсы персонажа и исторического костюма Met Museum CC0

## Лёгкие превью на `M:` (`<1 МБ` каждое)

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

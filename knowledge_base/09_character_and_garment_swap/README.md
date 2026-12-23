# Скилл `09_character_and_garment_swap` — Замена персонажа и одежды

Практический справочник по выбору системы для замены персонажа или виртуальной примерки костюма в видео. Все цифры измерены в одном бенчмарке `Dead Heat` (`15.083 s`, `362/362` кадров, `640×480`, `24 fps`, RTX 4090).

- **Единая сравнительная таблица и ссылки на все MP4:** [`guides/SWAP_COMPARISON_MATRIX.md`](guides/SWAP_COMPARISON_MATRIX.md)
- **Пресеты и воркфлоу для CLI, Tela Flow и Studio (`9/9 ready`):** [`guides/PRESETS_AND_WORKFLOWS.md`](guides/PRESETS_AND_WORKFLOWS.md)
- **Интерактивный HTML-отчёт со встроенным видеоплеером (архив на `V:`):** [`Compare_All_Systems.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/09_character_and_garment_swap/Compare_All_Systems.html)
- **Журнал экспериментов и найденные баги:** [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md)
- **Печатное руководство:** [`README_RU.pdf`](README_RU.pdf)
- **Визуальные сравнения:** [`examples/README.md`](examples/README.md)
- **Готовые шаблоны промптов:** [`templates/`](templates/)
- **Воспроизводимые обёртки (`WearAct 4090`, `normal_map` гид):** [`reference_code/README.md`](reference_code/README.md)

## Короткий итог

1. **Лучшая замена персонажа целиком (многосклеечное 15s видео):** **`OpenJutsu H3GreyMannequins + base_25`** (`CFG 1.0`, `RAW`, `16.3 мин`, `18.64 GiB`) — **12/12** точных склеек без швов и остаточной куртки.
2. **Почему 5 безмасковых LoRA не подошли на 15s:** `Viggle FRO`, `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1` и `Preprocessor Map v1.0 FRO 0.99` дают отличное качество на одиночных планах `≤124f`, но на `362f` с 6 склейками **все 5 сдвигают тайминг склеек** после `~f139`. `Preprocessor Map` при этом **полностью решил проблему выбора нужного актёра** (заменил только красного стрелка, не тронув зомби).
3. **Эталонная примерка одежды (сохраняя лицо, руки, склейки и перебивки):** **`Universal Garment Try-On v3.2`** (`wearact_openjutsu_hybrid`, `tools/garment_tryon_hybrid.py`) — бесшовный сглаженный серый манекен (устранён провал на `0:02` / `f036..f105`), посадка воротника (`s4 shear 0.772`), 2-проходный подоконный Stage 5.5 (`0/305 low_sat`, `0` флагов `20f`). Для быстрого превью на `59s` доступен **`WearAct-480p`** (`58.8 s`, `6.16 fps`).

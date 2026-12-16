# Примеры `07_banodoco_hivemind/examples/`

- [`sample_h3_search.md`](sample_h3_search.md) — сохранённый эталонный разбор реальных живых запросов `recent`, `search` (с `resources` и `--no-resources`) и `item` от `2026-12-16` по каналам `minimax_h3_*`.

## Правило хранения экспортов

- Внутри `knowledge_base/07_banodoco_hivemind/examples/` хранятся только компактные текстовые примеры и лёгкие скриншоты (`< 2 МБ`).
- Любые полные выгрузки JSON (`--out ...`), массовые треды, медиа-файлы Discord или выборки из архива HuggingFace ([`Banodoco/discord-archive`](https://huggingface.co/datasets/Banodoco/discord-archive)) сохраняйте строго на диск `V:`:
  `V:\Tela_Output\Sessions\<YYYY-MM-DD>\<NNN_slug>\`
- Живой публичный PostgREST эндпоинт: `https://ujlwuvkrxlvoswwkerdf.supabase.co/rest/v1` (read-only).

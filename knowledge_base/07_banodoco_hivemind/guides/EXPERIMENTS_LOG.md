# Журнал проверок и экспериментов (`07_banodoco_hivemind`)

## `2026-12-16` — Подключение `banodoco/hivemind` (`c2cc264`) и живой аудит каналов MiniMax-H3

- **Источник знаний:**
  - Запрос владельца со ссылкой на [`banodoco/brain-of-bndc`](https://github.com/banodoco/brain-of-bndc) (`main` @ `6be9c1f6410512943b5fd3cbe344652586aba4ee`).
  - Вендорен read-only клиент [`banodoco/hivemind`](https://github.com/banodoco/hivemind) (`main` @ `c2cc2640bb71d06fde50235971c58a3b2b581caf`, 13 файлов, `115 318 B`, MIT).
- **Проверка живого PostgREST (`https://ujlwuvkrxlvoswwkerdf.supabase.co/rest/v1`):**
  - Подтверждены 5 активных каналов H3 (`minimax_h3_resources`, `minimax_h3_chatter`, `minimax_h3_gens`, `minimax_h3_image`, `minimax_h3_training`) и 3 сводки (`daily_summaries`, `live_updates`, `updates`).
  - Зафиксировано, что таблицы из старого текста `SKILL.md` (`external_resources`, `distillations`) на сервере возвращают **HTTP 404**, а несуществующие имена каналов (например, `minimax_h3_comfyui`, `minimax_h3_lora`) возвращают **HTTP 500 (`57014`)**.
- **Проверенные команды `reference_code/hivemind_h3.py`:**
  - `channels` — корректно выводит 8 каналов и 5 пресетов `--scope`.
  - `recent --channel minimax_h3_resources --limit 5` — вернул 5 свежих постов от `2026-12-16` (включая `id=1582717971862650901`, `1582644196441858089`).
  - `recent` без флага `-X utf8` (Windows `cp1251` консоль) и в embedded `Python 3.12` (`work/regenerate/python/python.exe`) — завершился с кодом `0` без ошибок кодировки.
  - `search "turbo lora" --scope h3-core --limit 5` — вернул пул `209`, показал 3 H3-воркфлоу (`id=3198`, `3145`, `3080`) и 2 общих не-H3 графа из `resources` (`id=284`, `2180`) → подтверждена рекомендация использовать `--no-resources` для чистого поиска по переписке H3.
  - `search "veda" --scope h3 --no-resources --limit 5` — пул `69`, вернул 5 точных реплик `@Kijai`, `@WAS`, `@The Shadow (NYC)` из `#minimax_h3_resources` и `#minimax_h3_chatter` (а при единичном TLS-таймауте на одном из потоков `minimax_h3_training` частичный результат сохранён, выведено предупреждение).
  - `search "ref2va" --scope h3 --limit 5` — пул `348`, без ошибок объединил `resources` и каналы H3 (`H3_Serve_Ref2VA`, `H3_Local_MV_LipSync_Ref2VA_Turbo4`, `motion_pipeline_ref2va.json`, `Ref2VA-UtilsCollection.json`).
  - `item message 1582717971862650901 --json` — корректно вернул полный объект сообщения со строковым ID.
  - Прямой вызов апстрим-скрипта `upstream/executors/search/run.py --query "lora" --channel minimax_h3_chatter --limit 3` — `Showing 1-3 of 100 results`, код `0`.
  - Офлайн-автотесты (`3` теста с моком HTTP: отклонение нечисловых `snowflakes`, дедупликация и сохранение частичного ответа при `HTTP 500`, `--scope all --no-resources`) — `Ran 3 tests in 0.044s OK`.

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

## `2026-12-21` — Поиск по маскированию, инпейнтингу, `DD Soft` и PR `#15375`/`#15988`

- **Подключение в скиллы:** добавлен workspace-скилл [`.agents/skills/banodoco-hivemind/SKILL.md`](../../../.agents/skills/banodoco-hivemind/SKILL.md) (единый источник правды — `knowledge_base/07_banodoco_hivemind/SKILL.md`), проактивное правило поиска закреплено в `AGENTS.md`, `studio/AGENTS.md`, `tela_flow/AGENTS.md` и `skills/README.md`.
- **Ключевые проверенные находки сообщества (гипотезы + апстрим PR):**
  - **PR `#15988` (`Comfy-Org/ComfyUI`, фикс Issue `#15981`/`#15978`, `@Ablejones` `#minimax_h3_resources` `2026-09-06` `id=1545954374659084398`):** критически важно масштабировать `velocity` на `mask` перед внешним пересчётом `x0 = x - sigma * (mask * v)` (для дробных масок ошибка без этого достигала `0.6487` на `RTX 5090` при `sigma=0.45, mask=205/256`; после — `4.77e-7`).
  - **`DD Soft` синхронизация с `t_row`:** `@Ablejones` (`#minimax_h3_resources`, `2026-08-21`, `id=1540188840252153856`) и `@A.I.Warper` (`id=1540189475781746779`) отметили, что в ComfyUI `DD Soft` меняет только внешнюю маску, а DiT видит статичные метки `t_row`. В нашем C++ патче `t_row`, `mask_input`, `vel_mask` и `mask_output` считаются одной функцией `apply_diff_mask`.
  - **Чувствительность маски H3 и точность уровней:** `@seitanism` (`#minimax_h3_resources`, `2026-09-11`, `id=1547774849194139709`) указал, что 8-битное округление склеивает `0.996..1.0` в `1.0`; `@Ablejones` (`2026-09-07`, `id=1546662100192075828`) — ощутимый эффект маски часто начинается выше `~0.85`.
  - **Проверка AdaLN / Turbo при дробных масках:** `@Grimm1111` (`#minimax_h3_chatter`, `2026-08-09`, `id=1536143139952398406`) поймал краш обёрток, предполагающих `M <= 3` уникальных таймстепа. В `tela` (`dit.cpp:539`) размер таблицы динамический (`mod.timesteps.size()`).
  - **Сэмплеры и аудио:** `@PixWizardry` (`#minimax_h3_chatter`, `2026-08-06`, `id=1534715674914455653`) предупредил, что `euler_ancestral`/SDE портят звук (для видео-инпейнта с глухим аудио допустимо тестировать отдельно).
  - **Практика Python-обвязки:** `@ucren` (`2026-11-03`, `id=1567278228568023171`) — строгая кратность `32` для кропов и референсов; `@Kijai` (`2026-12-09`, `id=1580194532748828727`) — ореолы от Lanczos при даунскейле; `@djbfilmz` & `@mdkb` (`2026-12-18`, `id=1583457216592347179`) — приём `--reverse-shot` (обратный ход видео) для сложных выходов из кадра; `@Ablejones` (`2026-09-13`, `id=1548694703858384917`) — проверять `mean`-редукцию при раздувании `max`.
  - *Ограничение прогона:* 3 второстепенных запроса дали единичные TLS-таймауты на отдельных шардах (`minimax_h3_resources`, `minimax_h3_gens`, `live_updates`); ключевые посты подтверждены прямыми `item message` и диффами GitHub PR `#15375`/`#15988`.

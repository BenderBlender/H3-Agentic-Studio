# `07_banodoco_hivemind` — Быстрый поиск по MiniMax-H3 в базе Banodoco

> Для наглядного чтения откройте печатную памятку [`README_RU.pdf`](README_RU.pdf) или примеры в [`examples/sample_h3_search.md`](examples/sample_h3_search.md).

Этот раздел добавляет в базу знаний **Tela 2.0** локальный read-only инструмент для поиска практических советов, настроек, весов, воркфлоу и свежих обсуждений по **MiniMax-H3** в публичной базе сообщества **Banodoco Hivemind** (`https://github.com/banodoco/hivemind`, наполняемой Discord-ботом [`banodoco/brain-of-bndc`](https://github.com/banodoco/brain-of-bndc)).

## Что внутри

- [`SKILL.md`](SKILL.md) — основной плейбук и правила безопасности / приоритета источников.
- [`reference_code/hivemind_h3.py`](reference_code/hivemind_h3.py) — обёртка с пресетами под проверенные каналы MiniMax-H3 (`--scope h3`, `h3-core`, `summaries`, `h3-plus`, `all`).
- [`templates/h3_channels.json`](templates/h3_channels.json) — 8 проверенных каналов с точными строковыми Discord ID (`snowflakes`).
- [`guides/HIVEMIND_H3_SEARCH.md`](guides/HIVEMIND_H3_SEARCH.md) — подробный справочник по таблицам Supabase, ловушкам `57014`/`404`, фильтрам и проверке веток.
- [`upstream/`](upstream/SOURCE.txt) — зафиксированные MIT-файлы официального клиента `banodoco/hivemind` (только чтение).

## Готовые фразы для агента (скопируйте в чат)

> **Быстрый поиск по вопросу H3:**
> «Открой [`M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\SKILL.md`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/07_banodoco_hivemind/SKILL.md). Через `hivemind_h3.py` найди в Banodoco Hivemind (проверяя `--scope h3` и `--no-resources`), что сообщество советует по теме: **[ваш вопрос по MiniMax-H3]**. Собери сводку со ссылками на авторов, каналы и `message_id`. Настройки Телы и GPU не трогай.»

> **Мониторинг свежего за неделю:**
> «Проверь через `hivemind_h3.py recent` и `search --since YYYY-MM-DD --scope h3-plus`, что нового появилось по MiniMax-H3 в `#minimax_h3_resources`, `#minimax_h3_chatter` и `daily_summaries`. Покажи только конкретные воркфлоу, LoRA и настройки с прямыми ссылками.»

## Обновление зафиксированного апстрима

Если потребуется подтянуть более новую версию `banodoco/hivemind` (при сохранении проверок и совместимости с Windows):
1. Проверьте свежие коммиты на `https://github.com/banodoco/hivemind` (и при необходимости `banodoco/brain-of-bndc`).
2. Обновите 13 read-only файлов в `upstream/` (без `assets/mascot`, `eval/`, write-скриптов и POSIX `fcntl`-экспортёра) и пересчитайте SHA-256 в [`upstream/SOURCE.txt`](upstream/SOURCE.txt).
3. Прогоните `recent`, `search --scope h3`, `item message` и обновите [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) + [`README_RU.pdf`](README_RU.pdf).

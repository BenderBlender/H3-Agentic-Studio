# Технический справочник: Banodoco Hivemind для MiniMax-H3

## 1. Архитектура: как связаны `brain-of-bndc` и `hivemind`

```text
Banodoco Discord (каналы #minimax_h3_*, #daily_summaries и др.)
        │
        ▼ (архиватор + тема-редактор: https://github.com/banodoco/brain-of-bndc)
Supabase Cloud PostgreSQL + PostgREST
  https://ujlwuvkrxlvoswwkerdf.supabase.co/rest/v1
  (публичный ключ только для чтения: sb_publishable_O38oPBafrBoFrpi_rlWJvA_UJrulFsx)
        │
        ├──▶ Встроенные read-only исполнители: upstream/executors/{_common,search,get_item,refresh_media}
        └──▶ H3-обёртка Телы: reference_code/hivemind_h3.py + templates/h3_channels.json
                │
                ▼ (только stdlib Python, zero GPU, строго read-only)
        Неон / Астра 6.3 / операторы Tela Studio и Tela Flow
```

- Пользователь передал ссылку на [`banodoco/brain-of-bndc`](https://github.com/banodoco/brain-of-bndc) (`main` @ `6be9c1f`, 82 МБ) — это Discord-бот, который собирает базу и сам в `src/features/support/tools_support.py` ходит на тот же публичный PostgREST. Полный бот не вендорится на `M:`, так как требует токенов Discord/Supabase и не является клиентским CLI.
- Для быстрого поиска агентами в [`../upstream/`](../upstream/SOURCE.txt) зафиксированы 13 лёгких read-only файлов официального MIT-пакета [`banodoco/hivemind`](https://github.com/banodoco/hivemind) (`main` @ `c2cc264`), а весь офлайн-архив при необходимости доступен на HuggingFace: [`Banodoco/discord-archive`](https://huggingface.co/datasets/Banodoco/discord-archive).

---

## 2. Проверенные каналы MiniMax-H3 и сводок (актуально на 2026-12-16)

Полный машиночитаемый список хранится в [`../templates/h3_channels.json`](../templates/h3_channels.json). Все ID — строки (`snowflakes`).

| Канал | ID (строка) | Группа | Назначение |
|---|---|---|---|
| `minimax_h3_resources` | `1533923760984555875` | `h3` | Гайды, веса, LoRA, ссылки HF/GitHub и готовые воркфлоу |
| `minimax_h3_chatter` | `1532625331960152124` | `h3` | Обсуждение настроек, багов, квантизации, Veda/FlashAttn и промптов |
| `minimax_h3_gens` | `1533677158067736777` | `h3` | Рендеры сообщества с примерами промптов и режимов |
| `minimax_h3_image` | `1569740774478717008` | `h3` | Генерация изображений и входных кадров в ветке H3 |
| `minimax_h3_training` | `1533677235251183657` | `h3` | Тренировка LoRA, подбор датасетов и гиперпараметры |
| `daily_summaries` | `1507878962515148952` | `summaries` | Ежедневные структурированные сводки бота Brain of BNDC |
| `live_updates` | `1138790297355174039` | `summaries` | Оперативные сводки редактора тем |
| `updates` | `1138790534987661363` | `summaries` | Анонсы и обзорные посты |

Пресеты `--scope` в `hivemind_h3.py`:
- **`h3-core`**: `minimax_h3_resources`, `minimax_h3_chatter` (самый быстрый прицельный срез)
- **`h3`** *(по умолчанию)*: все 5 каналов `minimax_h3_*` + 1 параллельный запрос к `resources`
- **`summaries`**: `daily_summaries`, `live_updates`, `updates`
- **`h3-plus`**: все 8 каналов + `resources`
- **`all`**: глобальный поиск апстрима по всему корпусу Banodoco (`message_feed` + `resources`)

Дополнительные общие каналы (`extra_topics`, не входят в `h3` по умолчанию): `comfyui`, `resources`, `training_control_loras`, `vibecoding`.

---

## 3. Живая схема PostgREST vs устаревший `SKILL.md` апстрима

При живой проверке эндпоинта `2026-12-16` подтверждено расхождение между текстом [`../upstream/SKILL.md`](../upstream/SKILL.md) и реальным сервером / кодом v2-исполнителей [`../upstream/executors/search/run.py`](../upstream/executors/search/run.py) и [`../upstream/executors/get_item/run.py`](../upstream/executors/get_item/run.py):

- **Работают в продакшене:** `message_feed`, `message_filters`, `resources`, `resource_revisions`, edge-функция `refresh-media-urls`.
- **Возвращают `HTTP 404` (удалены в схеме v2):** `distillations` и `external_resources`. Флаг `--kinds distillation` также явно заблокирован в самом `search/run.py`.
- **Вызывает `HTTP 500` (`SQLSTATE 57014`, тайм-аут anon-роли ~3 с):**
  - текстовый поиск (`ilike`) по объединённому представлению `unified_feed`;
  - попытка угадать несуществующий `--channel` (например, `minimax_h3_comfyui`, `minimax_h3_lora`) с `order=created_at.desc`;
  - фильтры `Prefer: count=exact`, `select=*` на больших таблицах, длинные `and=` цепочки по `message_feed`.

---

## 4. Практические нюансы и защита Windows-среды

1. **Фильтрация глобального `resources` на общих словах:** таблица `resources` хранит графы ComfyUI по **всем** моделям (Wan, Qwen, Flux, H3) и оценивается выше (`+5` за заголовок против `+3` за текст сообщения). Если запрос содержит общие слова (`"turbo lora"`, `"upscale"`), используйте **`--no-resources`** (или `--kinds message`), чтобы видеть только живую переписку `#minimax_h3_*`.
2. **Discord snowflakes — только строки:** Python `json.loads` не теряет точность, но при передаче в JSON/CLI ID должны оставаться строками (`_SNOWFLAKE_FIELDS` в `hivemind_h3.py` принудительно приводит ID к `str`).
3. **Популярность:** ориентируйтесь на `reaction_count` (исторический счётчик), а не на `reactions`.
4. **Кодировка Windows PowerShell 5.1:** апстрим `_common.py` вызывает `json.dumps(..., ensure_ascii=False)` прямо в `sys.stdout`. Поэтому всегда запускайте Python с `-X utf8` (а `hivemind_h3.py` дополнительно вызывает `reconfigure(encoding="utf-8", errors="replace")`).
5. **Почему исключён `scripts/export_discord_channel.py`:** этот скрипт из апстрима импортирует POSIX-модуль `fcntl` и падает на Windows. Для чтения используйте `hivemind_h3.py` или `upstream/executors/search/run.py`.
6. **Лимиты `refresh-media`:** edge-функция обновления ссылок Discord расходует квоту Supabase, поэтому используйте `refresh-media <message_id>` точечно под конкретное найденное сообщение, а не пакетно.
7. **Терминология сообщества vs Тела 2.0:** в каналах `minimax_h3_*` часто обсуждают ComfyUI-ноды (`Veda`, `H3Serve`, сторонние лоадеры, нестандартные LoRA). Перед применением любого совета проверяйте его применимость к нативному движку `tela.exe` и не меняйте зафиксированные параметры (`Open H3 #10`, `v4fl_marked`, `CodecOPSD=OFF`, `Spark OFF/ON`, `X2/B32 OFF`) без явного A/B-теста.

# CLI-справочник `07_banodoco_hivemind/reference_code/`

- [`hivemind_h3.py`](hivemind_h3.py) — специализированная read-only обёртка (только стандартная библиотека Python, совместима с `Python 3.10` и embedded `Python 3.12` в `work/regenerate/python/`).

## Основные подкоманды `hivemind_h3.py`

```powershell
$hm = "M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\reference_code\hivemind_h3.py"
```

| Подкоманда | Что делает | Полезные флаги |
|---|---|---|
| `channels` | Показать проверенные H3-каналы и пресеты `--scope` (офлайн) | `--json`, `--out <путь>` |
| `search <запрос>` | Поиск по пресету каналов + `resources` с ранжированием апстрима | `--scope h3\|h3-core\|summaries\|h3-plus\|all`, `--channel <name>`, `--no-resources`, `--author <имя>`, `--since YYYY-MM-DD`, `--kinds message\|workflow\|...`, `--sort relevance\|recent`, `--limit 15`, `--json`, `--out <V:\...>` |
| `recent` | Последние сообщения выбранного канала по убыванию даты | `--channel minimax_h3_resources` (или `minimax_h3_chatter`), `--limit 15`, `--json`, `--out` |
| `item <kind> <id>` | Полный текст и метаданные `message`, `resource` или `revision` | `--revision-id <id>`, `--json`, `--out` |
| `thread <thread_id>` | Вся ветка обсуждения по возрастанию времени | `--limit 50`, `--json`, `--out` |
| `replies <message_id>` | Прямые ответы на конкретное сообщение (`reference_id`) | `--limit 30`, `--json`, `--out` |
| `pinned` | Закреплённые сообщения (`is_pinned=true`) | `--channel <name>`, `--limit 25`, `--json`, `--out` |
| `refresh-media <message_id>` | Получить свежие CDN-ссылки для вложений сообщения Discord | `--json`, `--out` |

## Прямой вызов вендоренных скриптов апстрима

Если нужен прямой постраничный обход одного канала или глобальный поиск ровно в оригинальном формате апстрима (всегда с `-X utf8` на Windows):

```powershell
C:\Python310\python.exe -B -X utf8 M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\upstream\executors\search\run.py --query "lora" --channel minimax_h3_chatter --limit 20 --out V:\Tela_Output\Sessions\<YYYY-MM-DD\NNN_slug>\hm_chatter_lora.json
```

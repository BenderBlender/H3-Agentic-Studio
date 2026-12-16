# Шаблоны `07_banodoco_hivemind/templates/`

- [`h3_channels.json`](h3_channels.json) — единый реестр проверенных Discord-каналов MiniMax-H3 и сводок Banodoco (со строковыми `id` и пресетами `--scope`: `h3-core`, `h3`, `summaries`, `h3-plus`, `all`). Используется скриптом [`../reference_code/hivemind_h3.py`](../reference_code/hivemind_h3.py).
- [`research_prompt.txt`](research_prompt.txt) — готовый шаблон промпта для агента (Неона, Астры 6.3 или нового чата) на быстрый read-only поиск по MiniMax-H3 без запуска GPU.

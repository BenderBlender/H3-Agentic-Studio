# Примеры живых запросов Hivemind для MiniMax-H3 (2026-12-16)

Ниже — реальные ответы публичной базы **Banodoco Hivemind**, снятые скриптом [`../reference_code/hivemind_h3.py`](../reference_code/hivemind_h3.py) в ходе верификации `2026-12-16`.

---

## 1. Свежие записи канала `#minimax_h3_resources` (`recent`)

```powershell
C:\Python310\python.exe -B -X utf8 M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\reference_code\hivemind_h3.py recent --channel minimax_h3_resources --limit 5
```

```text
[hivemind_h3:recent] показаны 5 | scope=minimax_h3_resources
1. [minimax_h3_resources] 2026-12-16 @Dream Making (id=1582717971862650901) https://discord.com/channels/1076117621407223829/1533923760984555875/1582717971862650901
   hoooly if that can work on videos that would be insane
2. [minimax_h3_resources] 2026-12-16 @Dream Making (id=1582688788789076114) https://discord.com/channels/1076117621407223829/1533923760984555875/1582688788789076114
   yeah now is just a matter of find the exact right settings for the upscale pass
3. [minimax_h3_resources] 2026-12-16 @Stef (id=1582656951328710707) https://discord.com/channels/1076117621407223829/1533923760984555875/1582656951328710707
   OMG this looks incredibly useful, thank you!
4. [minimax_h3_resources] 2026-12-16 @David Galardi (id=1582644196441858089) https://discord.com/channels/1076117621407223829/1533923760984555875/1582644196441858089
   Hey everyone 👋 I made a small thing for my own MiniMax H3 work and I'm sharing it in case it's useful to someone: Director Chat, an LLM chat that lives inside a ComfyUI node...
5. [minimax_h3_resources] 2026-12-16 @Al Bashar (id=1582607064021209233) https://discord.com/channels/1076117621407223829/1533923760984555875/1582607064021209233
   with goldeneye lora
```

---

## 2. Поиск по воркфлоу и сообщениям: `search "turbo lora" --scope h3-core`

Без флага `--no-resources` в выдачу включаются как сообщения каналов `minimax_h3_*`, так и глобальная таблица `resources` (оценка заголовка `+5` выше тела сообщения `+3`):

```powershell
C:\Python310\python.exe -B -X utf8 M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\reference_code\hivemind_h3.py search "turbo lora" --scope h3-core --limit 5
```

- `[vibecomfy-external]` `id=3198` — *MiniMax H3 Image-to-Video with Turbo LoRA and Audio* (`poplovexz/minimax-h3-comfyui-acceleration`, `h3-turbo-8.json`)
- `[vibecomfy-external]` `id=3145` — *MiniMax H3 Image-to-Video with Turbo LoRA and Audio* (`metantonio/comfyui-infinite-minimaxh3-loop`)
- `[vibecomfy-external]` `id=3080` — *MiniMax H3 Turbo Image-to-Video with LoRA* (`benny108/minimax-h3-video-stack`, `minimax_h3_turbo_int8convrot_12step_api.json`)

> **Важно про общие запросы:** так как `resources` ищет по всему корпусу Banodoco (`OR` по токенам), запрос вроде `"turbo lora"` также поднимает не-H3 графы Qwen/Flux (`id=284`, `id=2180`). Чтобы искать **строго по переписке MiniMax-H3**, добавляйте `--no-resources` (или `--kinds message`).

---

## 3. Чистый поиск по переписке H3 (`--no-resources`)

```powershell
C:\Python310\python.exe -B -X utf8 M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\reference_code\hivemind_h3.py search "veda" --scope h3 --no-resources --limit 5
```

```text
[hivemind_h3:search] показаны 5 | из пула 69 | scope=h3
1. [minimax_h3_resources] 2026-12-10 @The Shadow (NYC) (id=1580663234749272135) https://discord.com/channels/1076117621407223829/1533923760984555875/1580663234749272135
   nice finds, checking these out as it seems there is benefit a/b testing against Veda.
2. [minimax_h3_chatter] 2026-12-08 @WAS (id=1579991427587510373) https://discord.com/channels/1076117621407223829/1532625331960152124/1579991427587510373
   veda I think that was it
3. [minimax_h3_chatter] 2026-12-08 @Kijai (id=1579991236868186204) https://discord.com/channels/1076117621407223829/1532625331960152124/1579991236868186204
   Veda and vdn
4. [minimax_h3_resources] 2026-12-03 @The Shadow (NYC) (id=1578197397538869398) https://discord.com/channels/1076117621407223829/1533923760984555875/1578197397538869398
   Both Veda and Spectrum in play... Moo
5. [minimax_h3_chatter] 2026-11-02 @Kijai (id=1566828411970658426) https://discord.com/channels/1076117621407223829/1532625331960152124/1566828411970658426
   people still using the crappy VEDA thing 🫤
```

---

## 4. Полная карточка сообщения по ID (`item`)

```powershell
C:\Python310\python.exe -B -X utf8 M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\07_banodoco_hivemind\reference_code\hivemind_h3.py item message 1582717971862650901 --json
```

```json
{
  "item": {
    "message_id": "1582717971862650901",
    "content": "hoooly if that can work on videos that would be insane",
    "created_at": "2026-12-16T11:16:09.97+00:00",
    "author_name": "Dream Making",
    "channel_name": "minimax_h3_resources",
    "channel_id": "1533923760984555875",
    "guild_id": "1076117621407223829",
    "reactions": null
  },
  "cited_by": [],
  "kind": "message"
}
```

# Tela 2.0 · Точка входа для нового агента

**14 декабря 2026 · Windows · Tela 0.5.20 · workflow v10 · RTX 4090**

**Первое сообщение для нового чата**

> Продолжи проект Tela 2.0 в папке `M:\Neyrosety\Tela_MiniMax-H3`. Прочитай `START_HERE.md` в корне, выполни описанную там проверку только на чтение и кратко сообщи, что готово и какие ограничения остались. Ничего не меняй и не запускай рендер до следующего задания.

Работай по-русски в существующей папке `M:\Neyrosety\Tela_MiniMax-H3`. Здесь лежат локальная сборка, Studio, инструменты и архив. Git показывает старую базу `main / 17d99e5`. Часть рабочих файлов не отслеживается, поэтому свежий клон не восстановит эту установку. Сохрани локальные изменения и архив.

**Последняя задача завершена.** FP16 для кодирования изображений закреплён в обоих проходах общего воркфлоу (`draft_vae_encode=fp16` в черновике и `refine_vae_encode=fp16` в Stage 2 — `open_h3_regenerate.py` и `h3_regenerate_tiles.py`), а публикация новых `.regenerate`-папок переведена на `publish_bundle` для корректного наследования прав NTFS. Готовы три черновика ночной сцены с Софией, шагоходом и Бендером; для запуска Regenerate 2K по сохранённым комплектам Астры (`CodexSandboxOnline`) требуется одноразовое снятие блокировки ACL от имени Администратора и выбор дубля владельцем.

## Первые действия без рендера

Из PowerShell выполни проверку только на чтение. Она не открывает Studio и не загружает модели в GPU.

~~~powershell
Set-Location -LiteralPath 'M:\Neyrosety\Tela_MiniMax-H3'
& .\work\regenerate\python\python.exe -B -X utf8 .\tools\check_handoff.py
~~~

[Проверка](tools/check_handoff.py) сверяет SHA-256 рабочей DLL черновика (`h3_draft_cfg.dll`), проверяет читаемость файлов Studio и CLI (включая `h3_regenerate_workflow.py` и `h3_regenerate_tiles.py`, с `WARN` на отличие от архивного `workflow_sha256` после включения FP16 на втором проходе), а также проверяет манифесты, видео, латенты, промпты, картинки и веса. `CHECK` означает расхождение или недоступный файл, `WARN` — предупреждение (в том числе по архивному латенту или обновлённому воркфлоу), `SKIP` — пропущенную проверку. Код 0 допускает `WARN`.

Проверка `--probe-storage` подтверждает, что запись в `V:\Tela_Output` и `V:\Tela_Cache` из-под основной учётки `Djonny_Work` работает (`OK`), тогда как часть старых `.regenerate`-папок от прежней сессии `CodexSandboxOnline` заблокирована по ACL и требует сброса прав Администратором перед запуском второго прохода.

## Какой материал брать

- **Для утверждённой сцены** используй [оригинал № 10](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/10_Dynamic_CFG_only_draft.mp4) и [запись его запуска](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/_runs/10_Dynamic_CFG_only.json). Для второго прохода нужен именно `Monociclo_Compare\Sofia_Spark_OFF_06_08_09\_runs\10_Dynamic_CFG_only.regenerate\draft.safetensors` с SHA-256 из записи. MP4 проверен. При передаче доступ к этому латенту закрыт. Если нужен именно этот дубль, потребуется доступ к его комплекту. Пересчёт по сиду 24107 даёт другую композицию.
- **Для проверки повторяемости** используй [новый 24107](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24107_draft.mp4). Он побайтно совпал с двумя тестовыми прогонами FP16, включая 240 кадров, звук и латент. Совпадение проверено на этой машине с одинаковым кешем текста. Старый INT8-энкодер референсов менял порядок суммирования даже с фиксированным сидом. [Разбор причины](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Repeatability_10/REPORT.md).
- **Для продолжения выбранного нового дубля** открой `Monociclo_Compare\Sofia_Spark_OFF_06_08_09\Seeds_10_FP16\Sofia_10_<сид>.regenerate`. В каждом комплекте есть `workflow.json`, `draft.safetensors`, `draft.mp4` и `inputs`. Бери латент, промпт и шесть исходных изображений вместе, в порядке манифеста. В [промпте](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24107.regenerate/inputs/prompt.txt) Бендер указан пассажиром.

### Последние результаты

[Три ролика синхронно](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Compare_24107_24108_24109.mp4) · [Настройки и хеши](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/verification.json) · [Команда и окружение](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24107_run.json)

У всех трёх черновиков 1344 × 576, 24 кадра/с, 10 секунд. Менялся только сид. Звук в сравнении взят из 24107.

| Сид и видео | Время | Что видно в сцене |
|---|---:|---|
| [24107](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24107_draft.mp4) | 16 мин 10 с | В начале проезда Бендер виден со спины. |
| [24108](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24108_draft.mp4) | 15 мин 51 с | Видны капот и лобовое стекло. Бендер за рулём. |
| [24109](Monociclo_Compare/Sofia_Spark_OFF_06_08_09/Seeds_10_FP16/Sofia_10_24109_draft.mp4) | 16 мин 29 с | Бендер на пассажирском месте, за рулём человек. |

## Что закреплено по умолчанию

| Этап | Решение владельца |
|---|---|
| № 10, основной | `turbo_8step_dynamic_cfg`, FL2VA INT8, Turbo 8step 80%, Euler 8 шагов, Dynamic CFG 1,1 с расписанием `0.9 1.1 3.0 0.0`. |
| № 09, второй | `turbo_8step`, CFG 1. Используется также для Prompt Relay и оконных черновиков. Третий вариант — Turbo v4 100%. |
| Изображения | Исходные референсы, полные токены, лимит 1,5 Мп. При наличии картинок или Tail в обоих проходах `vae-video-enc=fp16` (`draft_vae_encode=fp16`, `refine_vae_encode=fp16`), видеодекодер INT8. |
| Черновик | Spark выключен. Distance Attention и Sigma Refiner включаются только по запросу. X2 Detail и B32 выключены. CodecOPSD выключен по умолчанию (`--ref-tokens full`, оставлен в системе как опция). В этой серии не было видеореференса и ControlNet. |
| Regenerate 2K | IC up4_nosharp (`B2`), Ref2VA INT8, 4 шага от σ 0,923077 по 3D-апскейлнутому латенту без `sharp.safetensors`, CFG 1, Spark включён, Distance Attention выключен, референсы `:max`. Для этой сцены 2688 × 1152 (прежние `IC hf8`, `up4` со Sharp и 5-шаговый Regenerate сохранены для выбора). |

Для воспроизводимости сохрани порядок референсов, текст, сид, профиль, версии и кеш текста. У последней серии лимит GPU 75%, бюджет VRAM 17 ГиБ и автолимит включён. Учитывай сохранённый выбор `gpu_auto_thermal`. Тяжёлые прогоны выполняй последовательно. Для сравнения сначала проверь черновик с `--draft-only`. Архивные скрипты содержат старые пути вывода и имена файлов. Каждому новому запуску задай уникальный полный путь.

## Где продолжать

- [Справочник установки](docs/TELA_LOCAL_GUIDE.md) содержит пути к дискам, настройки PowerShell, управление температурой и историю сравнений. [Лаунчер Studio](start_tela_studio.bat) использует Python 3.10. Не выводи `studio_config.json` целиком, в нём могут быть секреты.
- [Воркфлоу](tools/h3_regenerate_workflow.py) · [Studio](studio/app.py) · [Basic и Pro](studio/static/index.html) · [MCP](studio/mcp_server.py) · [второй проход](tools/open_h3_regenerate.py) · [описание Regenerate](docs/OPEN_H3_REGENERATE.md) · [промпты H3](studio/PROMPT_GUIDES.md).
- [Тесты воркфлоу](studio_tests/test_open_h3_regenerate.py) запускаются командой `& C:\Python310\python.exe -B -m unittest studio_tests.test_open_h3_regenerate`. Отдельный аудит переводов `test_i18n_audit` не запускается из-за отсутствия `tools.audit_i18n`. [Изменения FP16](file:///V:/Tela_Output/Archive/sofia_trace_summary/installed_fp16.patch) применены; копии прежних файлов и сводки перенесены в `V:\Tela_Output\Archive\sofia_trace_summary\`.
- Скачанные веса (ControlNet Union 2.0, CodecOPSD, RelayVSR ×2/×4, Flash VAE, SeedVR2 3B INT8 и IC LoRA `Open-H3-Regenerate-IC`) перенесены с `M:` в `V:\Tela_Models\` без жёстких ссылок. Девять разблокированных каталогов из `Monociclo_Compare` (включая `Blocking_H3_5s` и `Regenerate_2K_RelayVSR_x2`) перенесены в `V:\Tela_Output\Monociclo_Compare\` без старых латентов и кеша; оставшиеся 15 каталогов (включая `Sofia_Spark_OFF_06_08_09`) остаются на `M:` до снятия блокировки ACL Администратором.
- [Что нового в 0.5.20](docs/TELA_0520.md) · [сцена Three.js](file:///V:/Tela_Output/Monociclo_Compare/Blocking_H3_5s/Simple_Test/scene/shot.js) · [примитивы в 1344 × 576](file:///V:/Tela_Output/Monociclo_Compare/Blocking_H3_5s/Simple_Test/Compare_13_1344.html) · [глубина и SelfLift](file:///V:/Tela_Output/Monociclo_Compare/Blocking_H3_5s/Simple_Test/Compare_0520.html) · [RelayVSR и SeedVR2 после 2K](file:///V:/Tela_Output/Monociclo_Compare/Regenerate_2K_RelayVSR_x2/Compare.html).
- **[Инструкция агента по Tela Flow](docs/TELA_FLOW_AGENT_GUIDE.md)** · **[Лаунчер Tela Flow](start_tela_flow.bat)** — гайд по нодовому редактору, 15 пакам, 40 нодам и 38 готовым шаблонам, матрице совместимости Tela 0.5.20+, HTTP API `/api/flow/*`, CLI и расширяемым пакам.
- **[База знаний скиллов-проектов (`knowledge_base/`)](knowledge_base/INDEX.md)** · **[PDF-каталог](knowledge_base/00_Knowledge_Base_Guide_RU.pdf)** · **[Стандарт создания нового скилла](knowledge_base/HOW_TO_ADD_SKILL.md)** — накопленные пайплайны Неона и Астры 6.3, роли, шаблоны промптов, логи экспериментов: [`01_previz_blocking_animation`](knowledge_base/01_previz_blocking_animation/SKILL.md) (`v4fl_marked`), [`07_banodoco_hivemind`](knowledge_base/07_banodoco_hivemind/SKILL.md) (поиск H3-опыта), [`08_tessera_and_sam3_refinement`](knowledge_base/08_tessera_and_sam3_refinement/SKILL.md) (`Tessera`/`SAM3`/объекты 15s), [`09_character_and_garment_swap`](knowledge_base/09_character_and_garment_swap/SKILL.md) (`OpenJutsu GM` + **`Universal Garment Try-On v3.2`**), [`10_ref2va_scene_injection_and_glitch`](knowledge_base/10_ref2va_scene_injection_and_glitch/SKILL.md) (внедрение героя + V/H/S-глитч), [`11_mannequin_master`](knowledge_base/11_mannequin_master/SKILL.md) (манекены `#00B140` → `v4fl_marked` + `LMS 1×`), [`12_temporal_desmear`](knowledge_base/12_temporal_desmear/SKILL.md) (лестница де-смира без ComfyUI: Ступень 1 `HyRo34 V3 NC` / `De-RoPE`, Ступень 2 `ReTime + vae_roundtrip`, Studio + Flow `15/40/38`, демо на `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\`).

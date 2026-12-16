# Стандарт создания нового скилла-проекта (`HOW_TO_ADD_SKILL.md`)

Этот документ задаёт **строгий единый контракт**: если владелец просит *любого* агента (Неона, Астру 6.3, нового агента в Studio или чате) оформить новую папку со знаниями — например, по новому стилю анимации, работе с RefMod, озвучке/липсинку, освещению или сложным переходам — агент должен действовать **ровно по этому стандарту**.

---

## 1. Именование папки

- Используйте формат **`NN_<english_snake_case_slug>`** — только латиница, цифры и подчёркивание (никакой кириллицы и пробелов в путях Windows/CLI!).
- Проверьте последний номер в [`INDEX.md`](INDEX.md) и возьмите следующий (`02`, `03`, `04`...).
- Примеры хороших имён:
  - `02_cel_shaded_anime_style` — стиль анимации
  - `03_refmod_character_lock` — конвейер закрепления персонажей
  - `04_lip_sync_dialogue_audio` — синхронизация речи и аудио в Ref2VA

---

## 2. Обязательная структура папок и файлов

Скопируйте скелет из [`_template_project_skill/`](_template_project_skill/) в `knowledge_base/NN_<slug>/` (байтовым копированием, **без жёстких ссылок**) и заполните каждый файл:

```text
NN_<slug>/
├── SKILL.md                  # Главный документ с YAML frontmatter и пошаговым пайплайном
├── AGENTS.md                 # Быстрый роутер + жёсткие ограничения среды (M: vs V:, GPU, кэш)
├── README.md                 # Человеческое описание: что внутри, когда брать, примеры промптов
├── README_RU.pdf             # Визуальный A4 PDF с примерами (генерируется _build_pdfs.mjs)
├── roles/
│   ├── NEON_ROLE.md          # Что делает Неон/директор (или главный агент оркестрации)
│   └── ASTRA_ROLE.md         # Что делает Астра 6.3 / субагент (если задействована)
├── guides/
│   ├── <TECHNICAL_GUIDE>.md  # Настройки, формулы, пресеты, ограничения движка
│   └── EXPERIMENTS_LOG.md    # Журнал проверенных прогонов (сессия, параметры, [tela:perf], вывод)
├── templates/                # Готовые промпты, конфиги JSON, графы workflow.json
├── reference_code/           # Чистые воспроизводимые скрипты (без тяжелых библиотек/моделей)
└── examples/                 # Лёгкие раскадровки/скриншоты JPG/PNG (< 2 МБ) + README.md со ссылками на V:
```

### Обязательный YAML frontmatter для `SKILL.md`

```yaml
---
name: <kebab-case-skill-name>
description: <Краткое описание (1–3 предложения): что делает скилл, какие задачи решает и когда его активировать.>
version: "1.0"
updated: "YYYY-MM-DD"
agents: [neon, astra, studio]
status: draft   # draft | active | deprecated
---
```

---

## 3. Куда что сохранять (`M:` vs `V:` — строго разделять!)

| Что | Куда сохранять | Ограничения |
|---|---|---|
| Текст, гайды, логи, шаблоны `.md`/`.txt`/`.json` | `M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\NN_<slug>\` | UTF-8 без BOM |
| Лёгкие превью, раскадровки `.jpg` / `.png` для HTML и PDF | `...\knowledge_base\NN_<slug>\examples\` | До 2 МБ на файл, обязателен `examples\README.md` со ссылкой на исходник на `V:` |
| Эталонные скрипты без `node_modules` / без `three.js` | `...\knowledge_base\NN_<slug>\reference_code\` | Библиотеки брать из путей на `V:` или копировать только на `V:` |
| **Исходные превизы, финальные `.mp4`, `.wav`, `.safetensors`, латенты** | **`V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\`** | Никаких `.mp4` / весов на `M:` в `knowledge_base\`! |
| **Временные кадры, `TEMP`/`TMP`, профили Chrome, кэш Tela** | **`V:\Tela_Cache\tmp\`** | Ничего не писать на `C:` и в корень `M:` |
| **Копирование любых файлов между `M:` и `V:` или внутри `V:`** | Только байтовое копирование (`copy_file_verified` / `Copy-Item`) | **Запрещены жёсткие ссылки (hardlinks) и симлинки!** |

---

## 4. Сборка красивого `README_RU.pdf` для людей

1. Создайте HTML-исходник `knowledge_base\_pdf_src\NN_<slug>.html` по образцу `knowledge_base\_pdf_src\01_previz_blocking_animation.html` (светлая типографика для печати, шрифт `'Segoe UI', Arial, sans-serif`, встраивайте превью из `../NN_<slug>/examples/...`).
2. Обновите HTML каталога `knowledge_base\_pdf_src\catalog.html`, добавив строку нового скилла в таблицу и дерево каталогов.
3. Запустите генератор PDF из корня проекта (использует Chrome на CPU с `--disable-gpu`, профиль в `V:\Tela_Cache\tmp\chrome_kb_pdf`):
   ```powershell
   $env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
   node M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\_build_pdfs.mjs
   ```
4. Обязательно визуально проверьте обе сгенерированные страницы PDF (например, `read_file` по `.pdf`): читаемость кириллицы, отсутствие обрезанных таблиц и загруженные картинки.

---

## 5. Регистрация в проекте

После наполнения папки `NN_<slug>/` обязательно обновите:
1. [`knowledge_base/INDEX.md`](INDEX.md) — новая строка в таблице скиллов.
2. [`knowledge_base/README.md`](README.md) — краткая запись в списке скиллов.
3. `knowledge_base/00_Knowledge_Base_Guide_RU.pdf` — пересобрать командой `_build_pdfs.mjs` (чтобы человек видел новый скилл в главном PDF-каталоге).
4. При необходимости добавьте 1 строку-указатель в корневой [`AGENTS.md`](../AGENTS.md) и [`studio/AGENTS.md`](../studio/AGENTS.md) / [`tela_flow/AGENTS.md`](../tela_flow/AGENTS.md).

---

## 6. Готовые промпты для владельца (копируйте и подставляйте задачу)

### Вариант А — Создать новый скилл по новой теме / стилю анимации
> «Изучи [`M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\HOW_TO_ADD_SKILL.md`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/HOW_TO_ADD_SKILL.md) и [`INDEX.md`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/INDEX.md). Создай следующий по номеру скилл-проект для: **[опишите тему — например, комикс-шейдинг / покадровая пластика / стиль киберпанк-драмы]**. Возьми структуру из `_template_project_skill`, заполни `SKILL.md`, `AGENTS.md`, `README.md`, роли, шаблоны промптов и журнал экспериментов. Все тяжёлые рендеры и кэши складывай только на `V:`, превью (JPG) — в `examples/`, затем пересобери `README_RU.pdf` и общий `00_Knowledge_Base_Guide_RU.pdf`.»

### Вариант Б — Пополнить существующий скилл новыми результатами тестов
> «Открой [`knowledge_base/01_previz_blocking_animation/`](file:///M:/Neyrosety/Tela_MiniMax-H3/knowledge_base/01_previz_blocking_animation/SKILL.md), запиши результаты наших прогонов из сессии `V:\Tela_Output\Sessions\<YYYY-MM-DD\NNN_slug>` в `guides/EXPERIMENTS_LOG.md`, обнови рекомендации в `guides/` и пересобери `README_RU.pdf`.»

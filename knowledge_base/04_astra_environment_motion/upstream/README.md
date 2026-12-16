# 25_AstraEnvirementSkills

Полный комплект навыков (`SKILL.md`), плейбука, промптов, примеров и технической документации для работы агентов по созданию 3D-сцен, фотореалистичных браузерных окружений и motion-видео на базе **Astra 6.3** (Three.js, Blender, Python+FFmpeg, WebGPU HDR, Global Illumination).

## Источники
1. **@0xMovez — How to make motion videos with Astra 6.3:** https://movez-astra-motion.vercel.app/#setup
2. **OpenAI Developers — Building a photorealistic browser game with GPT-6.3 Astra (Afterlight):** https://developers.openai.com/blog/building-afterlight-with-astra

## Содержимое
- `AGENTS.md` — инструкция для AI-агента, как ориентироваться в папке и какой skill загружать.
- `skills/` — готовые навыки в формате `SKILL.md` (можно копировать в `.agents/skills/<name>/SKILL.md` или `~/.claude/skills/<name>/SKILL.md`):
  - `astra-motion-first-cut` — полный цикл создания первого проигрываемого cut/сцены из брифа, референсов и трека.
  - `astra-motion-storyboard` — раскадровка и аниматик из стиллов под музыку до тяжёлого рендера.
  - `astra-motion-fine-tune` — точечные правки существующей версии по заметкам.
  - `astra-environment-afterlight` — методика создания фотореалистичных 3D-окружений в браузере (гибридный GI, HDR, Web Audio, регресс-тесты камеры) по статье OpenAI Afterlight.
- `docs/`:
  - `movez-astra-motion-playbook.md` — все 12 глав плейбука с промптами, примерами и ссылками.
  - `movez-astra-motion-prompts.md` — выжимка всех 12 промптов плейбука.
  - `movez-astra-motion-examples.md` — 17 примеров с рецептами промптов и 6 open-source репозиториев.
  - `openai-building-afterlight-with-astra.md` — полная статья OpenAI Developers в чистом Markdown.
- `raw/movez_playbook.json` — исходный структурированный JSON плейбука.

<div align="center">

<img src="assets/banner.png" alt="3d-artist — скилл для работы с Blender в Codex и Claude Code" width="800">

**3D-художник для работы с Blender в Codex и Claude Code** — от автора YouTube-канала [@studioigor](https://www.youtube.com/@studioigor).

Пришлите агенту референс. Он создаст по нему локацию или персонажа в Blender и сравнит рендер с оригиналом.

[English](README.md) · [العربية](README.ar.md) · **Русский**

![Codex skill](https://img.shields.io/badge/Codex-skill-10A37F)
![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757)
[![YouTube @studioigor](https://img.shields.io/badge/YouTube-@studioigor-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/@studioigor)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## Установка одним промптом

Отправьте этот запрос в Codex или Claude Code.

```text
Установи скилл 3d-artist из https://github.com/studioigor/3d-artist-skill
```

Приложите референс и отправьте короткий запрос. В Codex используйте `$3d-artist`, в Claude Code — `/3d-artist`.

```text
$3d-artist Сделай локацию в Blender по этому референсу.
```

```text
/3d-artist Сделай персонажа в Blender по этому референсу.
```

## Что понадобится

Для разбора готового рендера достаточно агента, который умеет смотреть изображения. Чтобы редактировать сцену и делать новые рендеры, агенту нужен доступ к [Blender](https://www.blender.org/download/). В скилле только инструкции. В комплекте нет скриптов, дополнений и моделей.

Для ручной установки положите [SKILL.md](SKILL.md) в [`~/.agents/skills/3d-artist/`](https://developers.openai.com/codex/skills/) для Codex или в [`~/.claude/skills/3d-artist/`](https://code.claude.com/docs/en/skills) для Claude Code. Чтобы в Codex отображались название и описание скилла, скопируйте [agents/openai.yaml](agents/openai.yaml) в подпапку `agents/` внутри `3d-artist/`.

[Лицензия MIT](LICENSE) · [@studioigor](https://www.youtube.com/@studioigor)

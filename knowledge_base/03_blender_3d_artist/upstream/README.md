<div align="center">

<img src="assets/banner.png" alt="3d-artist — Blender skill for Codex and Claude Code" width="800">

**A 3D artist for Blender in Codex and Claude Code** — from the creator of [@studioigor](https://www.youtube.com/@studioigor) on YouTube.

Give your agent a reference image. It builds a 3D environment or character in Blender and compares the render with the original.

**English** · [العربية](README.ar.md) · [Русский](README.ru.md)

![Codex skill](https://img.shields.io/badge/Codex-skill-10A37F)
![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757)
[![YouTube @studioigor](https://img.shields.io/badge/YouTube-@studioigor-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/@studioigor)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## Install in one prompt

Send this to Codex or Claude Code.

```text
Install the 3d-artist skill from https://github.com/studioigor/3d-artist-skill
```

Attach a reference image and send a short prompt. Use `$3d-artist` in Codex or `/3d-artist` in Claude Code.

```text
$3d-artist Create a 3D environment in Blender from this reference.
```

```text
/3d-artist Create a character in Blender from this reference.
```

## What you need

For a critique, attach a render to a chat with an agent that can view images. To edit a scene or render a new view, the agent needs access to [Blender](https://www.blender.org/download/). The skill contains instructions only. No scripts, add-ons or models are bundled.

For manual installation, put [SKILL.md](SKILL.md) in [`~/.agents/skills/3d-artist/`](https://developers.openai.com/codex/skills/) for Codex or [`~/.claude/skills/3d-artist/`](https://code.claude.com/docs/en/skills) for Claude Code. For the display name and description in Codex, also copy [agents/openai.yaml](agents/openai.yaml) into the skill’s `agents/` folder.

[MIT License](LICENSE) · [@studioigor](https://www.youtube.com/@studioigor)

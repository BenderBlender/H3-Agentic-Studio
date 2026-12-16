# Сводка: архитектура Afterlight и плейбук `@0xMovez`

## 1. Фотореалистичный 3D-мир в браузере (OpenAI *Afterlight*)

Источник: [`upstream/docs/openai-building-afterlight-with-astra.md`](../upstream/docs/openai-building-afterlight-with-astra.md) и [`upstream/skills/astra-environment-afterlight/SKILL.md`](../upstream/skills/astra-environment-afterlight/SKILL.md).

- **Свет и GI:** статическое глобальное освещение запекается офлайн (C++ path tracer), а в рантайме добавляются реальные отражения и динамический 1-bounce фонарик.
- **Отладка экспозиции:** при проверке лайтмап и баланса света фиксируйте экспозицию (без автоподстройки), чтобы видеть реальные провалы и засветы.
- **Звук:** процедурный Web Audio API (шаги, фоновый эмбиент, реактивные эффекты) синхронизирован с геометрией и движением игрока.
- **Контроль качества:** автоматические регресс-тесты — обход фиксированных точек камеры с сохранением скриншотов и проверкой консоли на ошибки WebGL/WebGPU.

## 2. Motion-видео на Astra 6.3 (`@0xMovez`)

Источники: [`upstream/docs/movez-astra-motion-playbook.md`](../upstream/docs/movez-astra-motion-playbook.md), [`movez-astra-motion-prompts.md`](../upstream/docs/movez-astra-motion-prompts.md), [`movez-astra-motion-examples.md`](../upstream/docs/movez-astra-motion-examples.md).

- **12 глав плейбука:** от настройки среды и выбора стека (Three.js / Blender / Python+FFmpeg) до работы с референсами, камерой, типографикой, шейдерами, синхронизацией с аудио и финальным мастерингом.
- **Трёхступенчатый цикл:** `storyboard` (дешёвый аниматик из стиллов под бит) -> `first-cut` (полная проигрываемая сцена) -> `fine-tune` (точечные правки по списку замечаний).
- **17 примеров и 6 открытых репозиториев:** готовые ориентиры по длительности, стеку и структуре промптов.
